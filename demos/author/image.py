"""What the ELF file says: the memory, the lines, the functions and the variables."""

from bisect import bisect_right

from elftools.elf.elffile import ELFFile


def text(value):
    return value.decode() if isinstance(value, bytes) else value


class Image:
    def __init__(self, path):
        self.file = open(path, 'rb')
        elf = ELFFile(self.file)
        self.segments = [(s['p_paddr'], s.data()) for s in elf.iter_segments() if s['p_type'] == 'PT_LOAD' and s['p_filesz']]
        self.constant = [(s['sh_addr'], s['sh_addr'] + s['sh_size']) for s in elf.iter_sections()
                         if s['sh_flags'] & 2 and not s['sh_flags'] & 1]
        table = elf.get_section_by_name('.symtab')
        self.symbols = {s.name: s['st_value'] for s in table.iter_symbols() if s.name}
        sizes = [(s['st_value'], s['st_size'], s.name) for s in table.iter_symbols() if s['st_info']['type'] == 'STT_OBJECT']
        self.functions = sorted((s['st_value'] & ~1, s['st_size'], s.name) for s in table.iter_symbols()
                                if s['st_info']['type'] == 'STT_FUNC')
        self.rows, self.variables, self.inlined = [], [], []
        self.size = {value: size for value, size, _ in sizes}
        dwarf = elf.get_dwarf_info()
        for unit in dwarf.iter_CUs():
            self.unit(dwarf, unit)
        self.rows.sort(key=lambda row: row[0])          # stable: the last entry of an address wins
        self.starts = [row[0] for row in self.rows]
        self.variables.sort()
        self.calls = {}

    def unit(self, dwarf, unit):
        program = dwarf.line_program_for_CU(unit)
        version = program['version']
        folders = [text(f) if isinstance(f, bytes) else text(f.DW_LNCT_path) for f in program['include_directory']]
        base = text(unit.get_top_DIE().attributes['DW_AT_comp_dir'].value) if 'DW_AT_comp_dir' in unit.get_top_DIE().attributes else ''

        def file(number):
            entry = program['file_entry'][number if version >= 5 else number - 1]
            folder = folders[entry.dir_index] if version >= 5 else folders[entry.dir_index - 1] if entry.dir_index else ''
            name = text(entry.name)
            if name.startswith('/'):
                return name
            if folder and folder != base and folder != '.':
                name = folder.rstrip('/') + '/' + name
            return name.removeprefix('./')
        for entry in program.get_entries():
            s = entry.state
            if s is not None:
                self.rows.append((s.address, None if s.end_sequence else (file(s.file), s.line)))
        for die in unit.iter_DIEs():
            a = die.attributes
            if die.tag == 'DW_TAG_inlined_subroutine' and 'DW_AT_call_line' in a:
                self.inline(dwarf, unit, die, file(a['DW_AT_call_file'].value), a['DW_AT_call_line'].value)
            if die.tag == 'DW_TAG_variable' and 'DW_AT_location' in a and a['DW_AT_location'].form == 'DW_FORM_exprloc':
                where = a['DW_AT_location'].value
                if len(where) == 5 and where[0] == 3:       # a fixed address
                    address, known = int.from_bytes(bytes(where[1:]), 'little'), die
                    while 'DW_AT_decl_line' not in known.attributes or 'DW_AT_name' not in known.attributes:
                        key = next((k for k in ('DW_AT_specification', 'DW_AT_abstract_origin') if k in known.attributes), None)
                        if not key:
                            break
                        known = known.get_DIE_from_attribute(key)
                    if 'DW_AT_name' in known.attributes and 'DW_AT_decl_line' in die.attributes | known.attributes:
                        line = (a.get('DW_AT_decl_line') or known.attributes['DW_AT_decl_line']).value
                        place = a.get('DW_AT_decl_file') or known.attributes['DW_AT_decl_file']
                        self.variables.append((address, self.size.get(address, 4), text(known.attributes['DW_AT_name'].value),
                                               file(place.value), line))

    def inline(self, dwarf, unit, die, file, line):
        """A call that the compiler replaced by the function itself: where the code is, and where the call stood."""
        a, origin = die.attributes, die.get_DIE_from_attribute('DW_AT_abstract_origin')
        name, parent, depth = origin.attributes.get('DW_AT_name'), die.get_parent(), 0
        while parent is not None:
            depth, parent = depth + (parent.tag == 'DW_TAG_inlined_subroutine'), parent.get_parent()
        if 'DW_AT_ranges' in a:
            base = unit.get_top_DIE().attributes.get('DW_AT_low_pc')
            base, pieces = base.value if base else 0, []
            for entry in dwarf.range_lists().get_range_list_at_offset(a['DW_AT_ranges'].value, unit):
                if hasattr(entry, 'base_address'):
                    base = entry.base_address
                else:
                    offset = 0 if getattr(entry, 'is_absolute', False) else base
                    pieces.append((entry.begin_offset + offset, entry.end_offset + offset))
        elif 'DW_AT_low_pc' in a:
            low, high = a['DW_AT_low_pc'].value, a['DW_AT_high_pc']
            pieces = [(low, high.value if high.form == 'DW_FORM_addr' else low + high.value)]
        else:
            return
        self.inlined.append((depth, pieces, text(name.value) if name else '?', file, line))

    def places(self, pc):
        """[(file, line, function)] of an instruction, innermost first, with the calls that the compiler replaced."""
        if pc not in self.calls:
            rows, line = [], self.line(pc)
            inside = sorted((row for row in self.inlined if any(a <= pc < b for a, b in row[1])), key=lambda row: -row[0])
            for _, _, name, file, number in inside:
                if line:
                    rows.append((*line, name))
                line = file, number
            if line:
                rows.append((*line, self.function(pc)))
            self.calls[pc] = rows
        return self.calls[pc]

    def line(self, pc):
        """(file, line) of an instruction."""
        n = bisect_right(self.starts, pc) - 1
        return self.rows[n][1] if n >= 0 else None

    def function(self, pc):
        n = bisect_right(self.functions, (pc, 1 << 32, '')) - 1
        return self.functions[n][2] if n >= 0 else '?'

    def variable(self, address):
        """(name, file, line, offset) of the variable with a fixed place that has this address."""
        for start, size, name, file, line in self.variables:
            if start <= address < start + max(size, 1):
                return name, file, line, address - start
        return None

    def is_constant(self, address):
        v = self.variable(address)
        return bool(v) and any(a <= address < b for a, b in self.constant)
