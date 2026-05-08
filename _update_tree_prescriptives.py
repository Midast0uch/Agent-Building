p = r'C:\Users\midas\mcm-sdk-phase5\mcm\protocols\tree.py'
with open(p, encoding='utf-8') as f:
    t = f.read()

# Update VERIFY prescriptive
old_verify = 'LeafType.VERIFY: "EML: verify. run_command to test.",'
new_verify = 'LeafType.VERIFY: "EML: verify. run_command to test. If tests fail, re-edit and re-verify. ONE verify is enough when tests pass.",'

# Update RECORD prescriptive  
old_record = 'LeafType.RECORD: "EML: record. record_edit() -> record_test(). Then task is complete.",'
new_record = 'LeafType.RECORD: "EML: record. Call record_edit(file) first, then record_test(file, pass). record_edit is REQUIRED before record_test.",'

t = t.replace(old_verify, new_verify)
t = t.replace(old_record, new_record)

with open(p, 'w', encoding='utf-8') as f:
    f.write(t)

print("Updated tree prescriptives")