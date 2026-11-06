// HOPEFX-AI-TRADING — Copyright (c) 2026
// HOPEFX additions: GNU Affero General Public License v3.0. See ../LICENSE-AGPL.
// Upstream runtime remains covered by ../LICENSE (MIT).
'use strict';

// HOPEFX private security patch; see ../PATCH.md. This is not an upstream release.
// A pattern's character limit does not bound the recursive walkers' call depth.
const MAX_AST_DEPTH = 64;

const checkDepth = depth => {
  if (depth > MAX_AST_DEPTH) {
    const error = new SyntaxError(`braces AST depth exceeds the hard limit of ${MAX_AST_DEPTH}`);
    error.code = 'ERR_BRACES_DEPTH';
    throw error;
  }
};

// Before adding a container, reserve one level for its eventual leaf node.
// Root depth is zero: at most 63 nested containers, then a leaf at depth 64.
exports.assertParserDepth = stackLength => checkDepth(stackLength + 1);

// Iterative inspection, never recursive. Follow only child edges: real ASTs
// carry parent/prev references, which must not be mistaken for child nesting.
// A child cycle also reaches the depth limit; it cannot loop indefinitely.
exports.assertAstDepth = ast => {
  const pending = [{ node: ast, depth: 0 }];
  while (pending.length > 0) {
    const { node, depth } = pending.pop();
    checkDepth(depth);
    if (node && Array.isArray(node.nodes)) {
      for (const child of node.nodes) pending.push({ node: child, depth: depth + 1 });
    }
  }
};
