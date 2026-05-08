"""Fix client.py — add cache import and property"""
path = r"C:\Users\midas\mcm-sdk-phase5\mcm\client.py"

with open(path, "r", encoding="utf-8") as f:
    c = f.read()

# Add import
c = c.replace(
    "from .kyudo import Kyudo",
    "from .kyudo import Kyudo\nfrom .protocols.cache import ResponseCache"
)

# Add cache init after kyudo init
c = c.replace(
    "self._kyudo = Kyudo(self._store)",
    "self._kyudo = Kyudo(self._store)\n        self._cache = ResponseCache()"
)

# Add cache property - find the kyudo property and add after it
target = '''    def kyudo(self) -> 'Kyudo':
        """Kyudo health gate'''
replacement = '''    @property
    def cache(self) -> 'ResponseCache':
        """Response cache for deterministic tool responses."""
        return self._cache

    def kyudo(self) -> 'Kyudo':
        """Kyudo health gate'''

if target in c:
    c = c.replace(target, replacement)
    print("cache property added")

with open(path, "w", encoding="utf-8", newline="") as f:
    f.write(c)

print("client.py updated")
