"""用标准库检查源码依赖，包含函数内导入和相对导入。"""

import ast
from graphlib import TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2] / "src" / "voice_agent"
ALLOWED = {
    "domain": {"domain"},
    "application": {"application", "domain"},
    "interfaces": {"interfaces", "application", "domain"},
    "infrastructure": {"infrastructure", "application", "domain"},
    "bootstrap": {"bootstrap", "interfaces", "infrastructure", "application", "domain"},
    "main": {"bootstrap"},
    "__init__": set(),
}


def imports(path: Path):
    package = ".".join(path.parent.relative_to(ROOT.parent).parts)
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            for alias in node.names:
                yield f"{module}.{alias.name}"


def test_dependencies_point_inward_and_have_no_cycles():
    modules = {
        ".".join(path.relative_to(ROOT.parent).with_suffix("").parts): path
        for path in ROOT.rglob("*.py")
    }
    graph = TopologicalSorter()
    for name, path in modules.items():
        layer = name.split(".")[1]
        for target in imports(path):
            package, _, rest = target.partition(".")
            if package != "voice_agent":
                if layer in {"__init__", "domain", "application"}:
                    assert package in sys.stdlib_module_names, (name, target)
                continue
            assert rest.split(".")[0] in ALLOWED[layer], (name, target)
            # from pkg.module import Symbol 和 from pkg import module 解析到同一节点。
            dependency = target if target in modules else target.rpartition(".")[0]
            if dependency in modules:
                graph.add(name, dependency)
    graph.prepare()  # 遇到循环时抛出包含完整路径的 CycleError。
