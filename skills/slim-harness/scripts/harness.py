#!/usr/bin/env python3
"""Measure explicit session inputs and journal exact, individually reversible edits.

No semantic review, file discovery, generator execution, or git mutation occurs here.
"""
from __future__ import annotations

import argparse
import importlib.util
import hashlib
from difflib import SequenceMatcher
import unicodedata
import json
import os
from pathlib import Path
import re
import subprocess
import shlex
import sys


# Reuse the package's atomic text writer; importing it reads no runtime state.
_atomic_spec = importlib.util.spec_from_file_location('slim_atomic',
    Path(__file__).resolve().parents[3] / 'scripts/lib/codex_trust.py')
_atomic = importlib.util.module_from_spec(_atomic_spec)
_atomic_spec.loader.exec_module(_atomic)


def size(text):
    return dict(lines=len(text.splitlines()), words=len(text.split()), bytes=len(text.encode('utf-8')))


def frontmatter(text):
    """Read scalar discovery fields, including quoted and block YAML strings.

Reject unsupported discovery-field syntax rather than silently undercount it.
"""
    lines=text.splitlines(keepends=True)
    if not lines or lines[0].strip() != '---':
        return {}, text
    end=next((i for i in range(1,len(lines)) if lines[i].strip()=='---'),None)
    if end is None:
        raise ValueError('unterminated skill frontmatter')
    fields={}; i=1
    while i < end:
        match=re.match(r'^(name|description|when_to_use):\s*(.*?)\s*$',lines[i])
        i+=1
        if not match:
            continue
        key,value=match.groups()
        if value not in ('|','|-','|+','>','>-','>+'):
            continuation=i
            while continuation < end and (not lines[continuation].strip()
                    or lines[continuation].lstrip().startswith('#')):
                continuation+=1
            if continuation < end and lines[continuation][0:1].isspace():
                raise ValueError('unsupported multiline skill discovery scalar: '+key)
        if value in ('|','|-','|+','>','>-','>+'):
            block=[]
            while i < end and (lines[i][0:1].isspace() or not lines[i].strip()):
                block.append(lines[i]); i+=1
            import textwrap
            value=textwrap.dedent(''.join(block))
            if match.group(2).startswith('>'):
                # YAML folds adjacent nonempty lines; blank lines retain paragraph breaks.
                value=re.sub(r'(?<=\S)\n(?=\S)', ' ', value)
            if match.group(2).endswith('-'):
                value=value.rstrip('\n')
            elif not match.group(2).endswith('+'):
                value=value.rstrip('\n')+'\n'
        elif value.startswith('"'):
            value=json.loads(value)
        elif value.startswith("'") and value.endswith("'"):
            value=value[1:-1].replace("''", "'")
        elif value.startswith(('[','{','&','*','!')):
            raise ValueError('unsupported skill discovery scalar: '+key)
        else:
            value=re.split(r'\s+#',value,maxsplit=1)[0]
        fields[key]=value
    return fields, ''.join(lines[end+1:])


def token_estimate(text):
    """Shared review estimate, rounded up: four UTF-8 bytes per token."""
    return (len(text.encode('utf-8')) + 3) // 4


def startup_policy(manifest):
    # Only the explicitly supplied configuration is read, never an implicit home.
    config=json.loads(Path(manifest['config']).expanduser().read_text()) if manifest.get('config') else {}
    if not isinstance(config,dict):raise ValueError('startup config must be an object')
    policy=config.get('startup_budget', {})
    if not isinstance(policy,dict):raise ValueError('startup_budget must be an object')
    default=policy.get('default_tokens', 8000)
    sessions=policy.get('usage_sessions', 10)
    overrides=policy.get('directories', {})
    if not isinstance(overrides, dict):raise ValueError('startup_budget directories must be an object')
    for value in [default, sessions, *overrides.values()]:
        if type(value) is not int or value<=0:
            raise ValueError('startup_budget values must be positive integers')
    for path in overrides:
        if not isinstance(path,str) or not Path(path).expanduser().is_absolute():
            raise ValueError('startup_budget directory overrides must be absolute or ~/ paths')
    directory=str(Path(manifest.get('directory', '.')).expanduser().resolve())
    budgets={str(Path(path).expanduser().resolve()):value for path,value in overrides.items()}
    return directory, budgets.get(directory, default), sessions


def measure(manifest):
    """Only measure caller-attested loaded files; listed skills expose metadata only.

Kinds: rules, user-rules, skill, agent, role, output-style. The parent provides
role_paths from the actual definition and chain from root to session start.
"""
    tool=manifest['tool']
    if tool not in ('claude','codex'):
        raise ValueError('tool must be claude or codex')
    directory,budget,_=startup_policy(manifest)
    startup_files={}
    result=dict(over_limit=[], measured=[], unresolved=[])
    queue=list(manifest.get('files',[])); seen=set(); descriptions=[]; loaded_sizes={}
    while queue:
        item=queue.pop(0);loaded=item.get('loaded');kind=item['kind'];path=Path(item['path']).expanduser()
        if loaded not in ('full','auto','listed') or (loaded=='listed' and kind!='skill'):
            continue
        if kind=='output-style' and tool!='claude':
            continue
        if kind not in ('rules','user-rules','skill','agent','role','output-style'):
            raise ValueError('unsupported instruction kind: '+kind)
        key=(str(path.resolve()),kind,loaded)
        if key in seen:
            continue
        seen.add(key)
        if not path.is_file():
            result['unresolved'].append(str(path));continue
        text=path.read_bytes().decode('utf-8');stats=size(text);limits=[]
        if loaded!='listed':
            loaded_sizes[str(path.resolve())]=stats
            count=stats['lines'];limit=200;unit='lines'
            if kind=='skill':
                _,body=frontmatter(text);body_stats=size(body)
                count=body_stats['lines'];limit=500;unit='body lines'
                if body_stats['bytes']>20000:
                    limits.append(dict(unit='body bytes',measured=body_stats['bytes'],limit=20000))
            elif kind=='user-rules' and tool=='codex':
                count=stats['bytes'];limit=32768;unit='bytes'
            if count>limit:
                limits.append(dict(unit=unit,measured=count,limit=limit))
        if kind=='skill':
            fields,_=frontmatter(text);desc=fields.get('description','');when=fields.get('when_to_use','')
            stats['description_characters']=len(desc)
            descriptions.append(dict(path=str(path),characters=len(desc)))
            if len(desc)>1024:
                limits.append(dict(unit='description characters',measured=len(desc),limit=1024))
            if tool=='claude' and len(desc)+len(when)>1536:
                limits.append(dict(unit='description + when_to_use characters',measured=len(desc)+len(when),limit=1536))
        row=dict(path=str(path),source=str(path.resolve()),size=stats,limits=limits,
                 action='run /hippocampus:slim-harness on `'+str(path)+'`')
        # Listed-only bodies are not reported or used for size triggers.
        if loaded=='listed':
            row['size']=dict(description_characters=len(fields.get('description','')))
        startup_text=text
        if loaded=='listed':
            discovery=[fields.get('name',path.parent.name),item.get('listing_path',str(path)),fields.get('description','')]
            if tool=='claude' and fields.get('when_to_use'):discovery.append(fields['when_to_use'])
            startup_text=item.get('listing_text','\n'.join(discovery))
        source=str(path.resolve())
        # Full content supersedes a discovery listing; aliases/roles count once.
        if source not in startup_files or loaded!='listed':
            startup_files[source]=dict(path=str(path),tokens=token_estimate(startup_text))
        result['measured'].append(row)
        if limits:
            # One row per file, even if two limits are exceeded or the manifest repeats it.
            existing=next((r for r in result['over_limit'] if r['source']==row['source']),None)
            if existing:
                existing['size'].update(row['size'])
                for violation in limits:
                    if violation not in existing['limits']:existing['limits'].append(violation)
            else:result['over_limit'].append(row)
        if kind=='agent' and loaded!='listed':
            for role in item.get('role_paths',[]):
                role_path=Path(role).expanduser()
                if not role_path.is_absolute():role_path=path.parent/role_path
                queue.append(dict(path=str(role_path),kind='role',loaded='full'))
    if tool=='codex':
        chain=manifest.get('chain',[]);chain_stats=[]
        for named in chain:
            resolved=str(Path(named).expanduser().resolve())
            if resolved not in loaded_sizes:
                raise ValueError('chain member is not an attested loaded file: '+str(named))
            if resolved not in [p for p,_ in chain_stats]:chain_stats.append((resolved,loaded_sizes[resolved]))
        total={unit:sum(stats[unit] for _,stats in chain_stats) for unit in ('lines','words','bytes')}
        if total['bytes']>32768:
            result['over_limit'].append(dict(path='AGENTS.md chain',source='AGENTS.md chain',members=chain,
                size=total,limits=[dict(unit='bytes',measured=total['bytes'],limit=32768)],
                action='choose one chain member; run /hippocampus:slim-harness on that file'))
        if manifest.get('shortened_descriptions'):
            window=manifest.get('context_window')
            result['listing']=dict(budget=int(window*.02) if window else 8000,
                largest=sorted(descriptions,key=lambda d:d['characters'],reverse=True),trigger=False)
    inputs=[dict(name=item['name'],tokens=token_estimate(item['text'])) for item in manifest.get('inputs',[])]
    total=sum(row['tokens'] for row in startup_files.values())+sum(row['tokens'] for row in inputs)
    result['startup']=dict(directory=directory,budget_tokens=budget,tokens=total,
        overage_tokens=max(0,total-budget),files=list(startup_files.values()),inputs=inputs,
        complete=not result['unresolved'],method='estimate: ceil(UTF-8 bytes / 4) per input')
    return result


def markdown_table_cells(line):
    """Split unescaped pipes, allowing one optional outer delimiter per side."""
    line=line.strip(); cells=[]; start=0; escaped=False; has_pipe=False
    for index,char in enumerate(line):
        if char=='|' and not escaped:
            cells.append(line[start:index].strip());start=index+1;has_pipe=True
        escaped=char=='\\' and not escaped
    cells.append(line[start:].strip())
    if line.startswith('|'):cells.pop(0)
    if start==len(line) and has_pipe:cells.pop()
    return cells,has_pipe


def instruction_sentences(text):
    """Extract prose with physical line coordinates; see references/duplicates.md."""
    lines=text.splitlines(); start=0
    if lines and lines[0].strip()=='---':
        end=next((i for i in range(1,len(lines)) if lines[i].strip()=='---'),None)
        if end is None:raise ValueError('unterminated instruction frontmatter')
        start=end+1
    blocks=[]; block=[]; fence=None; comment=False; table=False; delimiter_line=None
    for number,line in enumerate(lines[start:],start+1):
        stripped=line.strip()
        marker=re.match(r'^(`{3,}|~{3,})',stripped)
        if fence:
            if re.fullmatch(re.escape(fence[0])+'{'+str(len(fence))+',}',stripped):fence=None
            continue
        if marker:
            if block:blocks.append(block);block=[]
            fence=marker.group(1);table=False;continue
        if comment or '<!--' in stripped:
            comment='-->' not in stripped;table=False
            if block:blocks.append(block);block=[]
            continue
        if table:
            if number==delimiter_line:continue
            # A table can contain short rows without a pipe; a blank or new
            # Markdown block ends it. Fences/comments are handled above.
            boundary=r'^(#{1,6}\s|>|(?:[-+*]|[0-9]+[.)])\s|[-*_]{3,}$)'
            if stripped and not re.match(boundary,stripped):continue
            table=False
        if number<len(lines):
            header,has_pipe=markdown_table_cells(stripped)
            delimiter,_=markdown_table_cells(lines[number])
            if (has_pipe and len(header)==len(delimiter) and delimiter
                    and all(re.fullmatch(r':?-+:?',cell) for cell in delimiter)):
                if block:blocks.append(block);block=[]
                table=True;delimiter_line=number+1;continue
        if not stripped or re.match(r'^(#{1,6}\s|\||[-*_]{3,}$)',stripped):
            if block:blocks.append(block);block=[]
            continue
        listed=re.match(r'^(?:[-+*]|[0-9]+[.)])\s+',stripped)
        if listed:
            if block:blocks.append(block);block=[]
            stripped=stripped[listed.end():]
        block.append((number,stripped))
    if block:blocks.append(block)
    sentences=[]
    for block in blocks:
        joined=''; coordinates=[]
        for number,line in block:
            if joined:joined+=' ';coordinates.append(number)
            joined+=line;coordinates.extend([number]*len(line))
        for match in re.finditer(r'\S.*?(?:[.!?](?=\s|$)|$)',joined):
            prose=match.group().strip()
            normalized=unicodedata.normalize('NFKC',prose).casefold().replace('’',"'")
            tokens=re.findall(r"\w+(?:'\w+)?",normalized)
            if len(tokens)<2 or len(' '.join(tokens))<10:continue
            sentences.append(dict(start_line=coordinates[match.start()],end_line=coordinates[match.end()-1],
                                  text=prose,tokens=tokens))
    return sentences


def duplicates(manifest):
    """Read only manifest-attested loaded files; report candidates without edits."""
    measured=measure(manifest)
    sources={row['source']:row for row in measured['measured'] if 'lines' in row['size']}
    files=[]
    for source,row in sorted(sources.items()):
        sentences=instruction_sentences(Path(source).read_bytes().decode('utf-8'))
        for sentence in sentences:
            sentence.update(path=row['path'],source=source)
        files.append(sentences)
    result=dict(duplicates=[],unresolved=measured['unresolved'])
    polarity={'not','no','never','always','only',"cannot","can't","don't","without"}
    for index,left in enumerate(files):
        for right in files[index+1:]:
            for a in left:
                for b in right:
                    at=a['tokens'];bt=b['tokens']
                    exact=at==bt
                    if not exact:
                        if min(len(at),len(bt))<8:continue
                        if min(len(' '.join(at)),len(' '.join(bt)))<40:continue
                        if 2*min(len(at),len(bt))/(len(at)+len(bt))<0.90:continue
                        if [t for t in at if t in polarity]!=[t for t in bt if t in polarity]:continue
                    score=1.0 if exact else SequenceMatcher(None,at,bt,autojunk=False).ratio()
                    if score<0.90:continue
                    spans=[{k:v for k,v in sentence.items() if k!='tokens'} for sentence in (a,b)]
                    result['duplicates'].append(dict(type='duplicate-rule',match='exact' if exact else 'near',
                        similarity=round(score,4),spans=spans,
                        action='run /hippocampus:slim-harness on the file that does not own this rule; confirm ownership with the user'))
    return result


def skill_sections(text):
    """Partition the body at ATX headings outside fences, without overlapping sizes."""
    _,body=frontmatter(text)
    sections=[]; title='Preamble'; lines=[]; start=1; fence=None
    for number,line in enumerate(body.splitlines(keepends=True),1):
        marker=re.match(r'^ {0,3}(`{3,}|~{3,})',line)
        if marker:
            if fence is None:fence=marker.group(1)
            elif re.fullmatch(re.escape(fence[0])+'{'+str(len(fence))+r',}\s*',line.strip()):fence=None
        heading=re.match(r'^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$',line) if fence is None else None
        if heading:
            if lines and ''.join(lines).strip():sections.append((title,start,''.join(lines)))
            title=heading.group(1);lines=[];start=number
        lines.append(line)
    if lines and ''.join(lines).strip():sections.append((title,start,''.join(lines)))
    return sections


def usage_markers(text):
    """Conservative lexical evidence: literal flags, paths and backticked commands."""
    markers=set(re.findall(r'(?<![\w-])--[a-zA-Z][\w-]*',text))
    markers.update(re.findall(r'(?<![\w./~-])(?:~?/|\.\.?/|[\w.-]+/)[\w./~{}<>-]+',text))
    for code in re.findall(r'(?<!`)`([^`\n]+)`(?!`)',text):
        if re.match(r'^[a-zA-Z][\w.-]*(?: +[\w./-]+)+$',code):markers.add(code)
    for fence in re.finditer(r'(?ms)^ {0,3}(`{3,}|~{3,})(?:bash|sh|shell|zsh|console)?[ \t]*\n(.*?)^ {0,3}\1[ \t]*$',text):
        for line in fence.group(2).splitlines():
            command=re.match(r'^\s*(?:\$ )?([a-zA-Z][\w.-]*)(?: +([a-zA-Z][\w-]*))?',line)
            if command:markers.add(command.group(1)+(' '+command.group(2) if command.group(2) else ''))
    return sorted(markers)


def usage_commands(name,arguments):
    """Normalize shell commands including Codex exec's literal JS cmd fields.

    Never evaluate JS or shell; dynamic expressions are deliberately unsupported.
    """
    if isinstance(arguments,dict):
        command=arguments.get('command',arguments.get('cmd'))
        return [command] if isinstance(command,str) else []
    if not isinstance(arguments,str):return []
    try:
        value=json.loads(arguments)
    except ValueError:value=None
    if isinstance(value,dict):return usage_commands(name,value)
    commands=[]
    for match in re.finditer(r'(?<![\w])(?:"cmd"|cmd|"command"|command)\s*:\s*("(?:[^"\\]|\\.)*")',arguments):
        commands.append(json.loads(match.group(1)))
    return commands


def usage_reads(name,arguments,commands):
    """Recognize complete Read calls and literal cat operands; no partial reads."""
    paths=[]
    if name.lower() in ('read','read_file') and isinstance(arguments,dict):
        if not any(k in arguments for k in ('offset','limit','start_line','end_line')):
            path=arguments.get('file_path',arguments.get('path'))
            if isinstance(path,str):paths.append(path)
    for command in commands:
        try:
            lexer=shlex.shlex(command,posix=True,punctuation_chars=';&|<>')
            lexer.whitespace_split=True;tokens=list(lexer)
        except ValueError:continue
        if any(token in ('|','|&','>','>>','<','<<') for token in tokens):continue
        groups=[];group=[]
        for token in tokens+[';']:
            if token in (';','&&','||','|','&'):
                groups.append(group);group=[]
            else:group.append(token)
        for group in groups:
            if not group or group[0]!='cat':continue
            operands=group[1:]
            if any(t.startswith('-') and t!='--' or t in ('<','>','>>','<<') for t in operands):continue
            paths.extend(t for t in operands if t!='--' and not any(c in t for c in '$*?'))
    return paths


def usage_transcript(path,tool):
    """Return ordered normalized calls and a stable session identity when present."""
    calls=[];by_id={};identity=None;position=0
    with path.open(encoding='utf-8') as handle:
        for number,line in enumerate(handle,1):
            if not line.strip():continue
            try:row=json.loads(line)
            except ValueError as error:raise ValueError(f'{path}:{number}: invalid transcript JSON') from error
            if not isinstance(row,dict):raise ValueError(f'{path}:{number}: expected a record object')
            if tool=='claude':
                identity=identity or row.get('sessionId')
                blocks=row.get('message',{}).get('content',[])
                if not isinstance(blocks,list):continue
            else:
                payload=row.get('payload',{})
                if row.get('type')=='session_meta':identity=payload.get('id') or payload.get('session_id') or identity
                blocks=[payload] if row.get('type')=='response_item' else []
            for block in blocks:
                if not isinstance(block,dict):continue
                kind=block.get('type');position+=1
                if kind in ('tool_use','function_call','custom_tool_call'):
                    args=block.get('arguments',block.get('input',{}));name=block.get('name','')
                    if kind=='function_call' and isinstance(args,str):
                        try:args=json.loads(args)
                        except ValueError:pass
                    call=dict(name=name,arguments=args,commands=usage_commands(name,args),complete=None,position=position,completed_at=None)
                    calls.append(call);by_id[block.get('call_id',block.get('id'))]=call
                elif kind in ('tool_result','function_call_output','custom_tool_call_output'):
                    call=by_id.get(block.get('tool_use_id',block.get('call_id')))
                    if call is None:continue
                    # Status is metadata, never text inside a file or command output.
                    metadata=[block]
                    if isinstance(block.get('output'),dict):metadata.append(block['output'])
                    failed=any(record.get('is_error') or record.get('isError') or record.get('truncated')
                        or record.get('exit_code') not in (None,0)
                        or record.get('status') in ('failed','error','cancelled','running','in_progress')
                        for record in metadata)
                    call['complete']=not failed;call['completed_at']=position
    return calls,identity or str(path.resolve())


def usage(manifest):
    """Aggregate literal section evidence from explicit transcripts and skill snapshots."""
    rows={};seen=set();unresolved=[];order=[];exports={};gaps=[]
    _,_,minimum=startup_policy(manifest)
    for session in manifest.get('sessions',[]):
        tool=session['tool']
        if tool not in ('claude','codex'):raise ValueError('tool must be claude or codex')
        transcript=Path(session['transcript']).expanduser()
        calls,identity=usage_transcript(transcript,tool)
        session_key=(tool,identity)
        signature=json.dumps(calls,sort_keys=True)
        if session_key in exports:
            if exports[session_key]!=signature:gaps.append('conflicting exports: '+identity)
            continue
        exports[session_key]=signature
        order.append(dict(tool=tool,session_id=identity))
        # Repeated exports or paths of the same session never inflate the minimum.
        for skill in session.get('skills',[]):
            path=Path(skill['path']).expanduser();source=str(path.resolve())
            recorded=skill.get('recorded_path',str(path))
            key=(tool,identity,source)
            if key in seen:continue
            loaded_at=next((i for i,c in enumerate(calls) if c['complete'] is True
                and recorded in usage_reads(c['name'],c['arguments'],c['commands'])),None)
            if loaded_at is None:continue
            seen.add(key)
            if not path.is_file():
                unresolved.append(str(path));continue
            text=path.read_bytes().decode('utf-8')
            # Look only at subsequent tool inputs, never outputs, reasoning, or listings.
            evidence=[]
            for call in calls[loaded_at+1:]:
                if call['position']<=calls[loaded_at]['completed_at']:continue
                # Skill reads themselves do not prove use of instructions in that skill.
                if recorded in usage_reads(call['name'],call['arguments'],call['commands']):continue
                args=call['arguments']
                evidence.append(json.dumps(args,ensure_ascii=False) if isinstance(args,dict) else str(args))
            for title,start,body in skill_sections(text):
                rowkey=(source,start)
                if rowkey not in rows:
                    rows[rowkey]=dict(path=str(path),section=title,body_start_line=start,size=size(body),
                        body_sha256=hashlib.sha256(body.encode()).hexdigest(),
                        tokens=token_estimate(body),sessions_loaded=0,sessions_with_evidence=0,
                        markers=usage_markers(body),matched_markers=[],observations={})
                row=rows[rowkey];row['sessions_loaded']+=1
                matched=[marker for marker in row['markers'] if any(re.search(
                    r'(?<![\w./-])'+re.escape(marker)+r'(?![\w./-])',value) for value in evidence)]
                if matched:row['sessions_with_evidence']+=1
                row['matched_markers']=sorted(set(row['matched_markers']+matched))
                row['observations'][session_key]=dict(tool=tool,session_id=identity,loaded=True,matched_markers=matched)
    sections=[];candidates=[]
    for row in rows.values():
        row['observations']=[row['observations'].get((item['tool'],item['session_id']),
            dict(**item,loaded=False,matched_markers=[])) for item in order]
        row['consecutive_sessions_without_evidence']=consecutive_without_evidence(row['observations'])
        row['status']='evidence of use' if row['sessions_with_evidence'] else 'no evidence of use'
        sections.append(row)
        if row['markers'] and row['sessions_loaded']>=minimum and row['sessions_with_evidence']<row['sessions_loaded']:
            candidates.append(dict(path=row['path'],section=row['section'],body_start_line=row['body_start_line'],
                sessions_loaded=row['sessions_loaded'],reason=f'evidence in fewer sessions than loaded (at least {minimum}); review for a possible split'))
    return dict(sections=sections,split_candidates=candidates,unresolved=sorted(set(unresolved)),
                minimum_sessions=minimum,session_order=order,coverage_gaps=gaps,
                window_complete=manifest.get('session_window_complete') is True and not gaps)


def consecutive_without_evidence(observations):
    count=0
    for observation in reversed(observations):
        if observation['loaded'] is not True or observation['matched_markers']:break
        count+=1
    return count


def replacement(current,before,after):
    """Check exact reversible spans before either ordinary edits or extraction."""
    if not before or not after:
        raise ValueError('include unchanged context around insertions and deletions')
    if current.count(before)!=1:
        raise ValueError('own lines are missing or ambiguous; use unique unchanged context')
    updated=current.replace(before,after,1)
    if updated.count(after)!=1:
        raise ValueError('result would be ambiguous to revert; include more unchanged context')
    return updated


def publish(writes):
    """Publish preflighted text changes; roll back only our still-matching writes.

    The first write is the recovery journal. Keep it if rollback encounters a
    foreign edit or another IO failure, so recovery never depends on CLI output.
    """
    def content(path):
        return path.read_bytes().decode('utf-8') if path.exists() else None
    directories=set()
    for path,(before,after) in writes.items():
        if path.is_symlink() or content(path)!=before:
            raise ValueError('file changed before publication: '+str(path))
        parent=path.parent
        while not parent.exists():
            directories.add(parent);parent=parent.parent
    written=[]
    try:
        for path,(_,after) in writes.items():
            if content(path)!=writes[path][0]:raise ValueError('file changed before publication: '+str(path))
            written.append(path)
            _atomic.restore_file(path,after)
    except (OSError,ValueError) as error:
        problems=[]
        for path in reversed(written):
            # Retain remaining references and the journal after a conflict.
            if problems:continue
            before,after=writes[path]
            try:
                current=content(path)
                if current==before:continue
                if current!=after:raise ValueError('independent edit at '+str(path))
                _atomic.restore_file(path,before)
            except (OSError,ValueError) as rollback_error:problems.append(str(rollback_error))
        for directory in sorted(directories,key=lambda p:len(p.parts),reverse=True):
            try:directory.rmdir()
            except OSError:pass
        if problems:raise ValueError('publication failed; recovery journal retained: '+'; '.join(problems)) from error
        raise


def _ask_contract():
    # Lazy: the unattended slim also imports this helper for measurements.
    spec=importlib.util.spec_from_file_location('extraction_checklist',
        Path(__file__).resolve().parents[3]/'scripts/lib/checklist.py')
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pending_asks(journal):
    """Prepare undelivered journal asks for the current writer without changing identity."""
    records=json.loads(Path(journal).expanduser().resolve().read_text())
    contract=_ask_contract();binding=contract.load_ask_binding();asks=[]
    for record in records:
        if 'ask' not in record:continue
        ask=contract.owned_ask(record['ask'],binding)
        receipt=record.get('ask_receipt')
        if binding and receipt:
            try:
                contract.require_ask_receipt(binding,receipt,ask)
            except ValueError:
                pass  # A stale owner receipt cannot settle this configured delivery.
            else:
                continue
        asks.append(dict(number=record['number'],ask=ask))
    return dict(asks=asks,binding=binding,merge_allowed=False)


def ask_delivered(journal,number,receipt):
    """Record delivery only after the writer confirms the configured saved owner."""
    journal=Path(journal).expanduser().resolve()
    old=journal.read_bytes().decode('utf-8');records=json.loads(old)
    record=next(r for r in records if r['number']==number)
    contract=_ask_contract();binding=contract.load_ask_binding()
    if not binding:raise ValueError('ask binding missing; extraction ask remains undelivered')
    ask=contract.owned_ask(record['ask'],binding)
    contract.require_ask_receipt(binding,receipt,ask)
    if not receipt:raise ValueError('a saved ask receipt is required')
    record.update(ask=ask,ask_receipt=receipt)
    publish({journal:(old,json.dumps(records,indent=2)+'\n')})
    return dict(id=ask['id'],number=number,receipt=receipt,merge_allowed=False)


def extract(request, journal):
    """Default observable demotions on a slim branch; no merge or transport."""
    if request['tool'] not in ('claude','codex'):raise ValueError('tool must be claude or codex')
    directory,_,minimum=startup_policy(request)
    root=Path(subprocess.check_output(['git','-C',directory,'rev-parse','--show-toplevel'],text=True).strip()).resolve()
    branch=subprocess.check_output(['git','-C',directory,'branch','--show-current'],text=True).strip()
    if not branch.startswith('slim/'):raise ValueError('extraction requires a slim branch')
    report=request['usage']
    report_minimum=report.get('minimum_sessions')
    if type(report_minimum) is not int or report_minimum<=0:
        raise ValueError('usage report requires positive minimum_sessions')
    minimum=max(minimum,report_minimum)
    if report.get('window_complete') is not True or report.get('unresolved') or report.get('coverage_gaps'):
        raise ValueError('usage report requires a complete consecutive session window')
    order=report.get('session_order')
    if not isinstance(order,list) or not order:raise ValueError('usage report requires session_order')
    identities=[]
    for item in order:
        if (not isinstance(item,dict) or item.get('tool') not in ('claude','codex')
                or not isinstance(item.get('session_id'),str) or not item['session_id']):
            raise ValueError('invalid session identity')
        identities.append((item['tool'],item['session_id']))
    if len(set(identities))!=len(identities):raise ValueError('duplicate session identity')
    journal=Path(journal).expanduser().resolve()
    old_journal=journal.read_bytes().decode('utf-8') if journal.exists() else None
    records=json.loads(old_journal) if old_journal is not None else []
    if not isinstance(records,list):raise ValueError('edit journal must be a list')
    plans=[];sources={};destinations=set();spans=set()
    for row in report['sections']:
        observations=row.get('observations')
        if not isinstance(observations,list) or len(observations)!=len(identities):
            raise ValueError('section requires observations for the complete session window')
        for observation,identity in zip(observations,identities):
            if (not isinstance(observation,dict)
                    or (observation.get('tool'),observation.get('session_id'))!=identity
                    or type(observation.get('loaded')) is not bool
                    or not isinstance(observation.get('matched_markers'),list)
                    or not all(isinstance(m,str) for m in observation['matched_markers'])
                    or (not observation['loaded'] and observation['matched_markers'])):
                raise ValueError('invalid section observation')
        if (type(row.get('sessions_loaded')) is not int or type(row.get('sessions_with_evidence')) is not int
                or row['sessions_loaded']!=sum(o['loaded'] for o in observations)
                or row['sessions_with_evidence']!=sum(bool(o['matched_markers']) for o in observations)):
            raise ValueError('section counts disagree with session observations')
        source=Path(row['path']).expanduser().resolve(strict=True)
        source.relative_to(root)
        if source==journal:raise ValueError('journal overlaps extraction source')
        text=source.read_bytes().decode('utf-8')
        section=next((body for title,start,body in skill_sections(text)
                      if title==row['section'] and start==row['body_start_line']),None)
        if section is None or hashlib.sha256(section.encode()).hexdigest()!=row.get('body_sha256'):
            raise ValueError('stale usage snapshot: '+str(source))
        markers=usage_markers(section)
        if row.get('markers')!=markers or any(m not in markers for o in observations for m in o['matched_markers']):
            raise ValueError('section markers disagree with snapshot')
        span=(source,row['body_start_line'])
        if span in spans:raise ValueError('duplicate extraction section')
        spans.add(span)
        # Prose-only instructions and the preamble cannot demonstrate non-use.
        if row['section']=='Preamble' or not markers:continue
        streak=consecutive_without_evidence(observations)
        if streak<minimum:continue
        digest=hashlib.sha256((branch+str(source.relative_to(root))+str(row['body_start_line'])+section).encode()).hexdigest()[:16]
        destination=source.parent/'references'/('startup-'+digest+'.md')
        destination.parent.resolve().relative_to(root)
        if destination.exists() or destination.is_symlink() or destination in destinations or destination==journal:
            raise ValueError('extraction destination exists or overlaps: '+str(destination))
        destinations.add(destination)
        newline='\r\n' if '\r\n' in section else '\n'
        heading=section.splitlines()[0]
        trailing=re.search(r'(?:\r?\n)+$',section)
        ending=trailing.group() if trailing else newline
        if ending.count('\n')<2:ending=newline*2
        pointer=heading+newline+'Read `'+str(destination.relative_to(source.parent))+'` when '+row['section']+' applies.'+ending
        original,current=sources.get(source,(text,text))
        sources[source]=(original,replacement(current,section,pointer))
        tokens=token_estimate(section)
        evidence={key:row[key] for key in ('sessions_loaded','sessions_with_evidence','body_sha256','observations')}
        evidence.update(minimum_sessions=minimum,consecutive_sessions_without_evidence=streak)
        ask=dict(id=digest,owner='chief',escalate_to='user',section=row['section'],tokens=tokens,usage=evidence,
            text=f"Moved {source.relative_to(root)} / {row['section']} ({tokens} estimated tokens) behind a pointer on {branch}. "
                 f"No evidence of use in the latest {streak} consecutive loaded sessions (required {minimum}). "
                 "Chief: escalate to the user before merge; retain the branch until the user approves. "
                 "Undo by restoring the section from its reference.",
            approval_required=True,applied=True,choices=[])
        record=dict(number=len(records)+len(plans)+1,source=str(source),before=section,after=pointer,
                    reverted=False,ask=ask,destination=str(destination),branch=branch)
        plans.append(record)
    if plans:
        contract=_ask_contract();binding=contract.load_ask_binding()
        if 'session_id' in request and (not isinstance(request['session_id'],str) or not request['session_id'].strip()):
            raise ValueError('session_id must name the producing session')
        for record in plans:
            record['ask']=contract.owned_ask(record['ask'],binding)
            record['ask']['provider']=request['tool']
            if 'session_id' in request:record['ask']['session_id']=request['session_id']
        if set(sources)&destinations:raise ValueError('extraction source overlaps destination')
        writes={journal:(old_journal,json.dumps(records+plans,indent=2)+'\n')}
        writes.update({Path(row['destination']):(None,row['before']) for row in plans})
        writes.update(sources)
        publish(writes)
    return dict(branch=branch,extractions=[dict(source=row['source'],destination=row['destination'],number=row['number']) for row in plans],
                asks=[row['ask'] for row in plans],merge_allowed=False)


def dirty_repositories(paths):
    repos=set()
    for path in paths:
        root=subprocess.run(['git','-C',str(Path(path).parent),'rev-parse','--show-toplevel'],capture_output=True,text=True)
        if root.returncode==0:
            repo=root.stdout.strip()
            status=subprocess.run(['git','-C',repo,'status','--porcelain'],capture_output=True,text=True,check=True)
            if status.stdout:repos.add(repo)
    return sorted(repos)


PRINCIPLES=('no new pointer into another repository or package','headings other files cite are kept',
            'extracted material stays inside the target directory')
POINTER=re.compile(r'`([^`\s]+)`|\]\(([^)\s]+)\)')
HEADING=re.compile(r'^#{1,6}[ \t]+(.+?)[ \t#]*$',re.M)


def home(source):
    """The target's repository, or its own directory outside git."""
    root=subprocess.run(['git','-C',str(source.parent),'rev-parse','--show-toplevel'],capture_output=True,text=True)
    return Path(root.stdout.strip()).resolve() if root.returncode==0 else source.parent


def local(raw,base):
    """A path as written, made absolute from base without following symlinks."""
    return Path(os.path.abspath(base/Path(raw).expanduser()))


def pointers(text,base):
    """Local paths named in backticks or link targets; placeholders and URLs are skipped."""
    found=set()
    for match in POINTER.finditer(text):
        raw=(match[1] or match[2]).split('#')[0]
        if '/' not in raw or '://' in raw or any(c in raw for c in '<>${}*'):continue
        found.add(local(raw,base))
    return found


PACKAGE=('package.json','pyproject.toml','Cargo.toml','go.mod','.claude-plugin','.codex-plugin')


def owner(path):
    """The repository or package holding path, or None for a plain location such as a scratch folder or a config file."""
    folder=next((p for p in (path,*path.parents) if p.is_dir()),None)
    if folder is None:return None
    root=subprocess.run(['git','-C',str(folder),'rev-parse','--show-toplevel'],capture_output=True,text=True)
    if root.returncode==0:return Path(root.stdout.strip()).resolve()
    return next((p for p in (folder,*folder.parents) if any((p/name).exists() for name in PACKAGE)),None)


def citing_files(source,root):
    """Other text files of the target's repository (or directory, outside git) that may cite its headings."""
    listed=subprocess.run(['git','-C',str(root),'ls-files','-z'],capture_output=True,text=True)
    paths=[root/name for name in listed.stdout.split('\0') if name] if listed.returncode==0 else list(root.iterdir())
    for path in paths:
        try:
            if path.resolve()==source or not path.is_file() or path.stat().st_size>1_000_000:continue
            yield path,path.read_text(encoding='utf-8')
        except (OSError,UnicodeDecodeError):continue


def cited(heading,text):
    """Whether text cites a heading by name: its anchor, a § reference, or the name quoted."""
    slug=re.sub(r'[^\w\- ]','',heading.lower()).replace(' ','-')
    return bool(re.search('#'+re.escape(slug)+r'(?![\w-])',text)) or any(
        form.format(heading) in text for form in ('§{}','§ {}','"{}"','“{}”','`{}`'))


def principle_findings(source,current,updated,destination=None):
    """Changes that break a slim principle; each is a finding for the user, never applied."""
    findings=[];root=home(source)
    for path in sorted(pointers(updated,source.parent)-pointers(current,source.parent)):
        other=None if path.is_relative_to(root) else owner(path)
        if other not in (None,root):
            findings.append(dict(principle=PRINCIPLES[0],detail=f'new pointer to {path}, inside {other}'))
    removed=sorted({m[1] for m in HEADING.finditer(current)}-{m[1] for m in HEADING.finditer(updated)})
    if removed:
        for path,text in citing_files(source,root):
            for heading in removed:
                if cited(heading,text):
                    findings.append(dict(principle=PRINCIPLES[1],detail=f'{path} cites removed heading "{heading}"'))
    if destination is not None:
        moved=(source.parent/Path(destination).expanduser()).resolve()
        if not moved.is_relative_to(source.parent):
            findings.append(dict(principle=PRINCIPLES[2],detail=f'{moved} is outside {source.parent}'))
    return findings


def edit(path,before,after,journal,mode='interactive',destination=None):
    if mode!='interactive':
        return dict(changed=False,needs_user=True,message='slim-harness needs the user present; edited nothing')
    source=Path(path).expanduser().resolve(strict=True);current=source.read_bytes().decode('utf-8')
    if before==after:return dict(changed=False,source=str(source),dirty_repositories=[])
    updated=replacement(current,before,after)
    findings=principle_findings(source,current,updated,destination)
    if findings:return dict(changed=False,source=str(source),findings=findings,dirty_repositories=[])
    journal=Path(journal).resolve()
    if journal==source:raise ValueError('journal overlaps source')
    old=journal.read_bytes().decode('utf-8') if journal.exists() else None
    records=json.loads(old) if old is not None else []
    record=dict(number=len(records)+1,source=str(source),before=before,after=after,reverted=False)
    publish({journal:(old,json.dumps(records+[record],indent=2)+'\n'),source:(current,updated)})
    return dict(changed=True,source=str(source),number=record['number'],principles_checked=list(PRINCIPLES),
                dirty_repositories=dirty_repositories([source]))


def revert(journal,number):
    journal=Path(journal).resolve();old=journal.read_bytes().decode('utf-8');records=json.loads(old)
    record=next(r for r in records if r['number']==number)
    source=Path(record['source']);current=source.read_bytes().decode('utf-8')
    if record['reverted']:return dict(changed=False,dirty_repositories=dirty_repositories([source]))
    if current.count(record['after'])!=1:
        raise ValueError('own lines changed or ambiguous; ask user to reconcile, never restore whole file')
    updated=current.replace(record['after'],record['before'],1);record['reverted']=True
    writes={journal:(old,json.dumps(records,indent=2)+'\n'),source:(current,updated)}
    preserved=None
    if record.get('destination'):
        destination=Path(record['destination'])
        if destination.is_file() and not destination.is_symlink():
            body=destination.read_bytes().decode('utf-8')
            if body==record['before']:writes[destination]=(body,None)
            else:preserved=str(destination)
        elif destination.exists() or destination.is_symlink():preserved=str(destination)
    publish(writes)
    return dict(changed=True,preserved_reference=preserved,dirty_repositories=dirty_repositories([source]))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='operation',required=True)
    p=sub.add_parser('measure');p.add_argument('manifest',type=Path)
    p=sub.add_parser('duplicates');p.add_argument('manifest',type=Path)
    p=sub.add_parser('usage');p.add_argument('manifest',type=Path)
    p=sub.add_parser('extract');p.add_argument('request',type=Path);p.add_argument('journal',type=Path)
    p=sub.add_parser('edit');p.add_argument('request',type=Path);p.add_argument('journal',type=Path)
    p=sub.add_parser('revert');p.add_argument('journal',type=Path);p.add_argument('number',type=int)
    p=sub.add_parser('asks');p.add_argument('journal',type=Path)
    p=sub.add_parser('ask-delivered');p.add_argument('journal',type=Path);p.add_argument('number',type=int);p.add_argument('receipt',type=Path)
    args=parser.parse_args()
    try:
        if args.operation=='measure':result=measure(json.loads(args.manifest.read_text()))
        elif args.operation=='duplicates':result=duplicates(json.loads(args.manifest.read_text()))
        elif args.operation=='usage':result=usage(json.loads(args.manifest.read_text()))
        elif args.operation=='extract':result=extract(json.loads(args.request.read_text()),args.journal)
        elif args.operation=='edit':result=edit(journal=args.journal,**json.loads(args.request.read_text()))
        elif args.operation=='asks':result=pending_asks(args.journal)
        elif args.operation=='ask-delivered':result=ask_delivered(args.journal,args.number,json.loads(args.receipt.read_text()))
        else:result=revert(args.journal,args.number)
        print(json.dumps(result,indent=2));return 1 if result.get('findings') else 0
    except (OSError,ValueError,KeyError,StopIteration) as error:
        print(str(error),file=sys.stderr);return 2

if __name__=='__main__':
    sys.exit(main())
