// Inventaire des fonctions nommées des modules ES, sans exécuter le code de l’interface.
import { readFileSync } from "node:fs";
import { parse } from "espree";

function parameter(node) {
  switch (node.type) {
    case "Identifier": return node.name;
    case "RestElement": return "..." + parameter(node.argument);
    case "AssignmentPattern": return parameter(node.left) + "=…";
    case "ObjectPattern": return "{ " + node.properties.map(p => parameter(p.value ?? p)).join(", ") + " }";
    case "ArrayPattern": return "[" + node.elements.map(p => p ? parameter(p) : "").join(", ") + "]";
    default: throw new Error(`Paramètre inconnu — ${node.type}`);
  }
}

function collect(file) {
  const tree = parse(readFileSync(file, "utf8"), {
    ecmaVersion: "latest",
    sourceType: "module",
    loc: true,
  });
  const result = [];
  function visit(node, parent, scope) {
    if (!node?.type) return;
    if (node.type === "ClassDeclaration") scope = [...scope, node.id.name];
    if (["FunctionDeclaration", "FunctionExpression", "ArrowFunctionExpression"].includes(node.type)) {
      let name = node.id?.name;
      if (!name && parent.type === "VariableDeclarator") name = parent.id.name;
      if (!name && parent.type === "MethodDefinition") name = parent.key.name;
      if (!name && parent.type === "Property" && parent.method) name = parent.key.name;
      if (name) {
        scope = [...scope, name];
        const args = node.params.map(parameter).join(", ");
        const signature = `${node.async ? "async " : ""}${scope.join(".")}(${args})`;
        result.push([signature, node.loc.start.line, ""]);
      }
    }
    for (const child of Object.values(node)) {
      if (Array.isArray(child)) child.forEach(item => visit(item, node, scope));
      else if (child?.type) visit(child, node, scope);
    }
  }
  visit(tree, null, []);
  return result;
}

const files = process.argv.slice(2);
console.log(JSON.stringify(Object.fromEntries(files.map(file => [file, collect(file)]))));
