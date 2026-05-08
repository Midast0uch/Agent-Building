with open('bootstrap/pin.py', 'r', encoding='utf-8', errors='replace') as f:
    lines = f.readlines()

# Find and modify the cmd_count output section
new_lines = []
i = 0
while i < len(lines):
    line = lines[i]
    # Look for the start of the output format we want to change
    if 'PiN Distribution' in line:
        # Skip this line and the print() below
        while i < len(lines) and 'print()' not in lines[i]:
            i += 1
        i += 1  # skip print()
        # Now add our new format
        new_lines.append("    # Print simple count by type\n")
        new_lines.append("    for ptype in sorted(type_counts.keys()):\n")
        new_lines.append("        count = type_counts[ptype]\n")
        new_lines.append("        print(f\"  {ptype}: {count}\")\n")
        new_lines.append("    print(f\"  Total: {total}\")\n")
    else:
        new_lines.append(line)
        i += 1

with open('bootstrap/pin.py', 'w', encoding='utf-8') as f:
    f.writelines(new_lines)
print("Done")