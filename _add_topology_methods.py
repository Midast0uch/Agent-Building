p = r'C:\Users\midas\mcm-sdk-phase5\mcm\protocols\topology.py'
with open(p, encoding='utf-8') as f:
    t = f.read()

old = '        # ORBIT: everything else\n        return "ORBIT"'

new = '''        # ORBIT: everything else
        return "ORBIT"

    def get_file_size(self, file_path: str) -> int:
        """Return line count for a file. 0 if file doesn't exist or can't be read.

        Used by read_file handler for medium-file redirection (A1).
        """
        from pathlib import Path
        try:
            return len(Path(file_path).read_text(encoding="utf-8", errors="replace").splitlines())
        except Exception:
            return 0

    def get_function_map(self, file_path: str) -> dict:
        """Parse a Python file and return def/class declarations with line numbers.

        Returns dict with 'functions' and 'classes' lists, each containing
        {'name': str, 'line': int, 'decorators': [str]}.

        Used by recall context and read_file redirection for surgical reads.
        """
        from pathlib import Path
        import ast
        result = {"functions": [], "classes": []}
        try:
            source = Path(file_path).read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    decorators = [d.id if isinstance(d, ast.Name) else str(d) for d in node.decorator_list]
                    result["functions"].append({
                        "name": node.name,
                        "line": node.lineno,
                        "decorators": decorators,
                    })
                elif isinstance(node, ast.ClassDef):
                    decorators = [d.id if isinstance(d, ast.Name) else str(d) for d in node.decorator_list]
                    methods = []
                    for child in node.body:
                        if isinstance(child, ast.FunctionDef):
                            methods.append({"name": child.name, "line": child.lineno})
                    result["classes"].append({
                        "name": node.name,
                        "line": node.lineno,
                        "decorators": decorators,
                        "methods": methods,
                    })
        except Exception:
            pass
        return result'''

t = t.replace(old, new)

with open(p, 'w', encoding='utf-8') as f:
    f.write(t)

print("Added get_file_size and get_function_map")