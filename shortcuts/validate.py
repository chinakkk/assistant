import plistlib, sys, re
def walk(o, f):
    f(o)
    if isinstance(o, dict):
        for v in o.values(): walk(v, f)
    elif isinstance(o, list):
        for v in o: walk(v, f)
bad = False
for path in sys.argv[1:]:
    d = plistlib.load(open(path, 'rb'))
    acts = d['WFWorkflowActions']
    seen_uuid, setvars, stack, errs = set(), set(), [], []
    for i, a in enumerate(acts):
        p = a['WFWorkflowActionParameters']; ident = a['WFWorkflowActionIdentifier']
        refs = []
        walk(p, lambda o: refs.append(o) if isinstance(o, dict) and 'Type' in o and o.get('Type') in ('Variable','ActionOutput') else None)
        for r in refs:
            if r['Type'] == 'ActionOutput' and r['OutputUUID'] not in seen_uuid: errs.append(f'{i} bad output ref')
            if r['Type'] == 'Variable' and 'VariableName' in r and r['VariableName'] not in setvars and r['VariableName'] != 'Repeat Item':
                errs.append(f'{i} var used before set: {r["VariableName"]}')
        # token strings: count of OBJ == attachments, ranges valid
        def chk(o):
            if isinstance(o, dict) and o.get('WFSerializationType') == 'WFTextTokenString':
                s = o['Value']['string']; att = o['Value']['attachmentsByRange']
                u = s.encode('utf-16-le')
                for k in att:
                    off = int(re.match(r'\{(\d+), 1\}', k).group(1))
                    if u[off*2:off*2+2].decode('utf-16-le') != '￼': errs.append(f'{i} bad range {k}')
                if s.count('￼') != len(att): errs.append(f'{i} obj count mismatch')
        walk(p, chk)
        if ident.endswith('setvariable') or ident.endswith('appendvariable'): setvars.add(p['WFVariableName'])
        seen_uuid.add(p['UUID'])
        if p.get('WFCondition') in (100, 101):  # «имеет любое значение»: на iPhone ненадёжно — if_count()
            errs.append(f'{i} condition has-any-value: use if_count')
        mode = p.get('WFControlFlowMode')
        if mode == 0: stack.append((ident, p['GroupingIdentifier']))
        elif mode == 1:
            if not stack or stack[-1] != (ident, p['GroupingIdentifier']): errs.append(f'{i} bad else')
        elif mode == 2:
            if not stack or stack.pop() != (ident, p['GroupingIdentifier']): errs.append(f'{i} bad end')
    if stack: errs.append('unclosed')
    print(path, len(acts), 'actions;', 'OK' if not errs else errs)
    bad = bad or bool(errs)
sys.exit(1 if bad else 0)
