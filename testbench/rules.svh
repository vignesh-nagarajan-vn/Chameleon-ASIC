// Every broken rule is counted by name, and so is every situation that came up
`ifndef RULES_SVH
`define RULES_SVH
package score;
  int broken[string], seen[string];
  function automatic void note(string rule, longint now);
    if (!broken.exists(rule)) $display("  %0t ns  rule broken: %s", now, rule);
    broken[rule]++;
  endfunction
endpackage
`define BROKEN(rule) score::note(rule, longint'($time))
`define SEEN(what) score::seen[what]++
`endif
