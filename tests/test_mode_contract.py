"""Exercise the tail control factory with a small Fusion input double."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]

class Items:
    def __init__(self):
        self.items = []
    def add(self, name, selected, icon=''):
        item = SimpleNamespace(name=name, index=len(self.items), isSelected=selected)
        self.items.append(item)
        return item

class Inputs:
    def __init__(self):
        self.controls = {}
    def itemById(self, key):
        return self.controls[key]
    def __getattr__(self, name):
        if not name.startswith('add'):
            raise AttributeError(name)
        def add(key, *args):
            control = SimpleNamespace(children=Inputs(), listItems=Items())
            self.controls[key] = control
            return control
        return add

class ModeContract(unittest.TestCase):
    def test_factory_and_selection(self):
        source = (ROOT/'KCCableGeneratorFull/tails42.py').read_text(encoding='utf8')
        tree = ast.parse(source)
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                     and n.name in ('create', 'mode60')]
        env = {}
        exec(compile(ast.Module(body=functions, type_ignores=[]), 'tails42.py', 'exec'), env)
        root = Inputs()
        core = SimpleNamespace(ValueInput=SimpleNamespace(createByReal=lambda x: x),
                               DropDownStyles=SimpleNamespace(TextListDropDownStyle=0))
        env['create'](root, core)
        group = root.itemById('tails42').children
        items = group.itemById('handleMode49').listItems.items
        self.assertEqual([x.isSelected for x in items], [False, False, True])
        for item in items:
            group.itemById('handleMode49').selectedItem = item
            self.assertEqual(env['mode60'](SimpleNamespace(inputs=root)), item.index)

if __name__ == '__main__':
    unittest.main()
