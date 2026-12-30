"""docs/writeup.md as a PDF, for scripts/release.sh. pandoc makes a page of it, and Chrome prints that.
Links to files of the repository lead to GitHub, at the tag."""

import argparse
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile

STYLE = """
@page { size: A4; margin: 17mm 17mm 18mm;
  @bottom-center { content: "Chameleon, version VERSION   " counter(page) " / " counter(pages);
    font: 7.5pt "Liberation Sans", Arial, sans-serif; color: #666 } }
body { font: 10pt/1.5 "Liberation Sans", Arial, sans-serif; color: #1a1a1a; margin: 0 }
h1 { font-size: 17pt; border-bottom: 1px solid #ccc; padding-bottom: 6pt; margin: 0 0 12pt }
h2 { font-size: 13.5pt; margin: 18pt 0 6pt } h3 { font-size: 11pt }
h1, h2, h3 { break-after: avoid; line-height: 1.25 }
p, li { orphans: 3; widows: 3 }
a { color: #1a5fb4; text-decoration: none }
img { display: block; margin: 8pt auto; max-width: 100%; max-height: 175mm; break-inside: avoid }
table { border-collapse: collapse; width: 100%; font-size: 8.5pt; line-height: 1.35; margin: 8pt 0 }
th, td { border: 1px solid #ccc; padding: 3pt 5pt; text-align: left; vertical-align: top }
th { background: #f3f5f7 } tr { break-inside: avoid }
code { font: 0.88em "Liberation Mono", Consolas, monospace; background: #f3f5f7; padding: 0 2pt }
pre { background: #f3f5f7; padding: 7pt 9pt; break-inside: avoid; white-space: pre-wrap }
pre code { padding: 0 }
.film { display: block; text-align: center; font-size: 8.5pt; color: #555 }
"""


def chrome():
    for name in (os.environ.get('CHROME_BIN'), 'google-chrome', 'chromium', 'chromium-browser', 'chrome',
                 '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'):
        if name and shutil.which(name):
            return shutil.which(name)
    sys.exit('release_pdf.py: no Chrome found. Set CHROME_BIN')


def last_picture(folder, name):
    """Paper cannot show a film, and Chrome prints its first picture, which may be empty."""
    try:
        from PIL import Image
    except ImportError:
        sys.exit('release_pdf.py: %s is a film. To print its last picture: pip install pillow' % name)
    with Image.open(os.path.join(folder, name)) as film:
        film.seek(film.n_frames - 1)
        film.convert('RGB').save(os.path.join(folder, name + '.png'))
    return '<img src="%s.png"><em class="film">The last picture of a film.</em>' % name


def main():
    a = argparse.ArgumentParser()
    a.add_argument('source')
    a.add_argument('pdf')
    a.add_argument('--version', required=True)
    a.add_argument('--date', required=True)
    a.add_argument('--blob', required=True, help='where links to files lead')
    a.add_argument('--doi')
    a = a.parse_args()
    with open(a.source, encoding='utf-8') as f:
        text = f.read()
    title = re.match(r'# (.+)', text).group(1)
    text = re.sub(r'<!--.*?-->\n?', '', text, flags=re.S)
    text = re.sub(r'^\[!\[.*\n', '', text, count=1, flags=re.M)       # the row of badges

    def link(m):
        picture, words, to = m.groups()
        if picture or re.match(r'[a-z]+:|#', to):
            return m.group(0)
        path, _, part = to.partition('#')
        where = os.path.normpath(os.path.join('docs', path))
        return '[%s](%s%s%s)' % (words, a.blob[:-len('docs/')], where, '#' + part if part else '')
    text = re.sub(r'(!?)\[([^\]]*)\]\(([^)\s]+)\)', link, text)
    doi = ' DOI: [%s](https://doi.org/%s).' % (a.doi, a.doi) if a.doi else ''
    byline = ('Vignesh Nagarajan, Texas A&M University. Version %s, %s.%s Code and evidence: '
              '[github.com/vignesh-nagarajan-vn/Chameleon-ASIC](%s). In the browser: '
              '[vigneshnagarajan.me/Chameleon-ASIC](https://vigneshnagarajan.me/Chameleon-ASIC/).\n'
              % (a.version, a.date, doi, a.blob.replace('/blob/', '/tree/')[:-len('/docs/')]))
    text = re.sub(r'\A(# .+\n)', lambda m: m.group(1) + '\n' + byline, text)
    body = subprocess.run(['pandoc', '-f', 'gfm', '-t', 'html5', '--no-highlight'], input=text, stdout=subprocess.PIPE,
                          text=True, encoding='utf-8', check=True).stdout
    body = re.sub(r'<img[^>]*src="([^"]+\.gif)"[^>]*>', lambda m: last_picture(os.path.dirname(a.source), m.group(1)), body)
    page = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>%s</title><style>%s</style></head><body>%s</body></html>'
            % (html.escape(title), STYLE.replace('VERSION', a.version), body))
    missing = [s for s in re.findall(r'<img[^>]*src="([^"]+)"', page)
               if not os.path.exists(os.path.join(os.path.dirname(a.source), s))]
    if missing:
        sys.exit('release_pdf.py: pictures that are not in the tag: ' + ', '.join(missing))
    name = os.path.join(os.path.dirname(os.path.abspath(a.source)), 'release.html')     # next to its pictures
    with open(name, 'w', encoding='utf-8') as f:
        f.write(page)
    with tempfile.TemporaryDirectory() as profile:
        run = subprocess.run([chrome(), '--headless', '--no-sandbox', '--disable-gpu', '--disable-component-update',
                              '--disable-background-networking', '--user-data-dir=' + profile,
                              '--no-pdf-header-footer', '--print-to-pdf=' + os.path.abspath(a.pdf), 'file://' + name],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if run.returncode or not os.path.exists(a.pdf):
        sys.exit('release_pdf.py: Chrome wrote no PDF\n' + run.stdout[-2000:])


if __name__ == '__main__':
    main()
