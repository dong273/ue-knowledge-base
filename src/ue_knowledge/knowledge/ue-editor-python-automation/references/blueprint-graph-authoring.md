# Authoring Blueprint graphs from Python

Observed on UE 5.7.4 with the editor scripting libraries. This complements
blueprint-graph-authoring-pitfalls in the editor-tools topic; read that first
for the graph-editing fundamentals, then use this page for the Python-specific
failure modes.

## Graph enumeration is reflection-protected

`EdGraph.Nodes` is not reliably readable from Python through the property
reflection path. When the direct property read returns nothing or is blocked,
enumerate nodes by class and filter by the graph's outer:

```python fragment
import unreal

def nodes_of(graph):
    return [
        node for node in unreal.get_objects_of_class(unreal.EdGraphNode)
        if node.get_outer() == graph
    ]
```

Named graphs resolve through the Blueprint editor library
(`BlueprintEditorLibrary.find_graph(blueprint, name)`) — do not construct
graph names by string concatenation.

## `compile_blueprint` has no return value

The Python wrapper returns `None` on both success and failure. It is not a
`bool`, so `if compile_blueprint(bp):` silently treats every compile as
failed (or, negated, as success). Success has to be proven another way:

- read the Blueprint's compile status/errors through whatever accessor the
  current build exposes, and fail on a non-empty error list;
- and/or assert the post-compile state that motivated the edit (the graph
  now contains the expected node, the class default changed), plus the
  absence of compile errors in the captured log tail.

Do not infer success from "no exception" — the wrapper raises on very little.

## Typed pins first

Wildcard, array, struct and dispatcher nodes must be created from an already
typed pin; a generic node picks a container type from the first connection and
cannot be repaired afterwards. Read back the node class, the pin's
`container_type`, and the connection list before compiling. A generic
`Array_Contains` created against an untyped pin produced four compile errors in
a real run — the graph editor accepts it, the compiler does not.

## One event entry per event

A Blueprint that ends up with two enabled `ReceiveBeginPlay` event nodes
compiles with a conflict error. When adding an entry point, first enumerate
existing event nodes for the same function name, verify their connections,
then delete the duplicate and relink — never add blindly and hope the compile
catches it.

## Pure functions cannot carry execution pins

A node with an execution pin (for example a `SetText`-style setter) cannot be
spliced into a pure function graph. Check the node's purity flag or inspect
its pin set before wiring; a "it looks connected" graph that fails to compile
is the usual outcome.

## CDO property names may be normalized

Blueprint class-defaults written from Python sometimes expose properties in
snake_case (`set_editor_property("some_property", value)`) even when the
C++/Blueprint name is PascalCase. Try the canonical name first, then the
normalized one, and always read the value back to confirm it stuck. A
`set_editor_property` that silently ignores an unknown name is the worst
failure mode here.

## Batch writes are not atomic

Writing many nodes in one script does not roll back on failure: a partial
graph can land on disk. The reliable shape is:

- one node per call, `save=False` during authoring;
- read back each node before the next;
- a unique run id, a retry budget of one, and an explicit failure path that
  reloads the last clean checkpoint;
- save only after the full graph compiles and the readback matches.

See `ue-procedural-generation` for the batch-authoring cost discussion and
`ue-editor-tools/references/blueprint-graph-authoring-pitfalls.md` for the
graph-level rules.
