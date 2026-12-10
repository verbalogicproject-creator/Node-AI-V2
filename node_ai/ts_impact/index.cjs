const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");
const root = process.argv[2];
const names = JSON.parse(fs.readFileSync(0, "utf8")).filter(name => /\.tsx?$/.test(name));
const config = ts.findConfigFile(root, ts.sys.fileExists);
let options = {jsx: ts.JsxEmit.Preserve, noEmit: true};
if (config && path.relative(root, config) === "tsconfig.json") {
  const file = ts.readConfigFile(config, ts.sys.readFile);
  options = ts.parseJsonConfigFileContent(file.config || {}, ts.sys, root).options;
}
const program = ts.createProgram(names.map(name => path.join(root, name)), options);
const checker = program.getTypeChecker();
const definitions = {}, edges = [], ids = new Map(), diagnostics = [], unresolved = [];
const files = program.getSourceFiles().filter(sf => names.includes(path.relative(root, sf.fileName).split(path.sep).join("/")));
function scan(node, file, owner, collect) {
  const relative = path.relative(root, file.fileName).split(path.sep).join("/");
  const line = file.getLineAndCharacterOfPosition(node.getStart(file)).line + 1;
  if (node.name && (ts.isFunctionDeclaration(node) || ts.isClassDeclaration(node) || ts.isMethodDeclaration(node) || ts.isVariableDeclaration(node) && node.initializer && ts.isArrowFunction(node.initializer))) {
    owner += "." + node.name.getText(file);
    if (collect) {
      definitions[owner] = {file: relative, line};
      ids.set(node, owner);
    }
  }
  if (!collect && (ts.isCallExpression(node) || ts.isExpressionWithTypeArguments(node))) {
    let symbol = checker.getSymbolAtLocation(node.expression.name || node.expression);
    if (symbol && symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    const target = symbol?.declarations?.map(declaration => ids.get(declaration)).find(Boolean);
    if (!target && ts.isPropertyAccessExpression(node.expression)) {
      unresolved.push({source: owner, file: relative, line, expression: node.expression.getText(file).slice(-150)});
    }
    if (target) edges.push({source: owner, target, relation: ts.isCallExpression(node) ? "calls" : "inherits", file: relative, line});
  }
  if (!collect && ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)
      && ["jest.spyOn", "vi.spyOn"].includes(node.expression.getText(file))
      && node.arguments.length >= 2 && ts.isStringLiteral(node.arguments[1])) {
    const method = checker.getTypeAtLocation(node.arguments[0]).getProperty(node.arguments[1].text);
    const target = method?.declarations?.map(declaration => ids.get(declaration)).find(Boolean);
    if (target) edges.push({source: owner, target, relation: "mocks", file: relative, line});
  }
  ts.forEachChild(node, child => scan(child, file, owner, collect));
}
for (const collect of [true, false]) for (const file of files) {
  scan(file, file, path.relative(root, file.fileName).split(path.sep).join("/"), collect);
}
for (const issue of program.getSemanticDiagnostics().slice(0, 30)) diagnostics.push(ts.flattenDiagnosticMessageText(issue.messageText, " "));
process.stdout.write(JSON.stringify({definitions, edges, diagnostics, unresolved}));
