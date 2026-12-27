"""只读检查 TechKB Vault。用法和语义复核要求见维护指南。"""
import argparse
import os
import re
import stat
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
VAULT = ROOT / 'vault'
GRADE_GUIDE = VAULT / '00-知识库导航' / '知识掌握等级说明.md'
IGNORE = {'.git', '.obsidian', '.trash', '__pycache__', 'techkb-local'}
CN = '零一二三四五六七八九'
CIRCLED = '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'
GRADES = dict(zip('ABCD', ('必须熟记', '必须理解', '能够查阅', '了解即可')))
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')
ATX = re.compile(r'^ {0,3}(#{1,6})(?:[ \t]+(.*)|$)')
INLINE = re.compile(r'(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)')
LINK = re.compile(r'(?<!\\)!?\[[^\]\n]*\]\((<[^>\n]*>|(?:[^()\n]|\([^()\n]*\))*)\)')
CHAPTER = re.compile(r'第([零一二三四五六七八九十百\d]+(?:[、至～][零一二三四五六七八九十百\d]+)*)章'
                     r'(?:[ 的]*第 *(\d+(?:[、～至]\d+)*) *节)?')


def chinese(n):
    if n < 10:
        return CN[n]
    if n < 100:
        return (CN[n // 10] if n >= 20 else '') + '十' + (CN[n % 10] if n % 10 else '')
    return str(n)


def safe_type(path):
    # 不跟随符号链接、目录联接或其他 Windows 重解析点。
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('拒绝符号链接或重解析点')
    if stat.S_ISDIR(info.st_mode):
        return 'dir'
    if stat.S_ISREG(info.st_mode):
        return 'file'
    raise ValueError('不是普通文件或目录')


def component(name):
    if (name.casefold() in IGNORE or name.endswith((' ', '.'))
            or re.search(r'[<>:"\\|?*\x00-\x1f]', name)
            or re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM\d|LPT\d)(\..*)?', name)):
        raise ValueError('禁止访问或不可移植的路径分量 ' + repr(name))


def locate(start, raw):
    """逐级核对真实目录项，越界前停止，不对不可信路径调用 resolve。"""
    if raw.startswith(('/', '\\')) or '\\' in raw:
        raise ValueError('须使用 Vault 内相对路径和正斜杠')
    current = start
    for part in raw.split('/'):
        if not part or part == '.':
            continue
        if part == '..':
            if current == VAULT:
                raise ValueError('路径越出 Vault')
            current = current.parent
            continue
        component(part)
        names = os.listdir(current)
        if part not in names:
            if any(name.casefold() == part.casefold() for name in names):
                raise ValueError('路径大小写不符 ' + part)
            raise ValueError('本地目标不存在 ' + part)
        current /= part
        safe_type(current)
    return current


def github(text):
    plain = re.sub(r'[*`~]', '', text.lower())
    return ''.join('-' if c == ' ' else c for c in plain
                   if c in ' -_' or not unicodedata.category(c).startswith(('P', 'S')))


def scan(text, emit):
    """提取普通 ATX 大纲和正文行。围栏、前置元数据与示例注释不作为正文。"""
    headings, body = [], []
    fence = None
    quote_fence = None
    front = comment = False
    role = ''
    for i, line in enumerate(text.splitlines(), 1):
        if i == 1 and line.strip() == '---':
            front = True
            continue
        if front:
            if line.strip() in ('---', '...'):
                front = False
            elif re.fullmatch(r'role:\s*(short|navigation)\s*', line):
                role = line.split(':', 1)[1].strip()
            continue
        if fence:
            if re.fullmatch(r' {0,3}' + fence[0][0] + '{' + str(len(fence[0])) + r',}\s*', line):
                fence = None
            continue
        if comment:
            if '-->' not in line:
                continue
            comment = False
            line = line.split('-->', 1)[1]
        # 引用内的代码是示例。引用结束时 Markdown 会隐式关闭其容器。
        quoted = re.match(r'^(?: {0,3}> ?)+(.*)$', line)
        if quoted:
            marker = FENCE.match(quoted[1])
            if quote_fence:
                if marker and marker[1][0] == quote_fence[0] and len(marker[1]) >= len(quote_fence) and not marker[2].strip():
                    quote_fence = None
                continue
            if marker:
                quote_fence = marker[1]
                body.append((i, '', 'code'))
                continue
        else:
            quote_fence = None
        marker = FENCE.match(line)
        if marker:
            fence = marker[1], i
            body.append((i, '', 'code'))
            continue
        listed = re.match(r'^ {0,3}(?:[-*+]|\d+\.) +(.*)$', line)
        if listed and FENCE.match(listed[1]):
            fence = FENCE.match(listed[1])[1], i
            body.append((i, '', 'code'))
            emit(i, 'Q03', '列表嵌套围栏按简单缩进处理，需人工复核', 'WARNING')
            continue
        if line.startswith(('    ', '\t')):
            if line.strip():
                body.append((i, '', 'indent'))
                if '](' in line:
                    emit(i, 'Q16', '缩进代码与嵌套列表内的引用需复核', 'WARNING')
            continue
        if '<!--' in line:
            line = INLINE.sub(' ', line)
            line = re.sub(r'<!--.*?-->', '', line)
        if '<!--' in line:
            comment = True
            line = line.partition('<!--')[0]
        heading = ATX.match(line)
        if heading:
            title = re.sub(r'(?:^|\s)#+\s*$', '', heading[2] or '').strip()
            headings.append((i, len(heading[1]), title))
        if line.strip():
            body.append((i, line, 'heading' if heading else 'text'))
    if fence:
        emit(fence[1], 'Q03', '代码围栏未闭合')
    if front or comment:
        emit(1, 'Q03', '前置元数据或注释未闭合，后续内容无法检查', 'INPUT')
    return headings, body, role


class Check:
    def __init__(self):
        self.counts = Counter()
        self.checked = self.skipped = 0
        self.cache = {}

    def report(self, path, line, rule, reason, level='ERROR'):
        self.counts[level] += 1
        if level == 'INPUT':
            self.skipped += 1
        print(f'{path}:{line} [{rule}] {level} {reason}')

    def walk(self, folder):
        try:
            for p in sorted(folder.iterdir()):
                if p.name.casefold() in IGNORE:
                    self.skipped += 1
                    continue
                try:
                    component(p.name)
                    kind = safe_type(p)
                    if kind == 'dir':
                        yield from self.walk(p)
                    elif p.suffix.lower() == '.md':
                        yield p
                except ValueError as exc:
                    self.skipped += 1
                    self.report(p.relative_to(ROOT), 1, 'Q16', str(exc))
                except OSError as exc:
                    self.report(p.relative_to(ROOT), 1, 'Q16', str(exc), 'INPUT')
        except OSError as exc:
            self.report(folder.relative_to(ROOT), 1, 'Q16', str(exc), 'INPUT')

    def selected(self, files):
        if safe_type(VAULT) != 'dir':
            raise ValueError('vault 必须是普通目录')
        if files is None:
            yield from self.walk(VAULT)
            return
        for arg in dict.fromkeys(files):
            try:
                name = arg.replace('\\', '/')
                if not name.startswith('vault/'):
                    raise ValueError('请提供以 vault/ 开头的仓库相对路径')
                path = locate(VAULT, name[6:])
                if path.suffix.lower() != '.md' or safe_type(path) != 'file':
                    raise ValueError('输入必须是 Markdown 文件')
                yield path
            except (ValueError, OSError) as exc:
                self.report(arg, 1, 'Q16', str(exc), 'INPUT')

    def anchors(self, path, headings):
        anchors = Counter()
        seen = Counter()
        for _, _, title in headings:
            slug = github(title)
            tail = '-' + str(seen[slug]) if seen[slug] else ''
            seen[slug] += 1
            anchors.update({title, slug + tail})
        self.cache[path] = anchors
        return anchors

    def link(self, path, raw, line, emit, image=False):
        uri = re.sub(r"""\s+(?:"[^"]*"|'[^']*')$""", '', raw.strip())
        uri = uri.strip('<>')
        if re.match(r'(?i)^(https?://|mailto:)', uri):
            return
        try:
            if not uri or uri in ('#', '<>') or re.search(r'%(?![a-fA-F0-9]{2})', uri):
                raise ValueError('空链接或 URL 编码不合法')
            name, _, fragment = uri.partition('#')
            name = unquote(name.partition('?')[0].strip('<>'), errors='strict')
            fragment = unquote(fragment.rstrip('>'), errors='strict')
            target = locate(path.parent, name) if name else path
            if image and (not name or safe_type(target) != 'file'):
                raise ValueError('图片目标必须指向文件')
            if not fragment:
                return target
            if target.suffix.lower() != '.md' or safe_type(target) != 'file':
                emit(line, 'Q16', '非正文片段需查看目标格式 ' + raw, 'WARNING')
                return
            if target not in self.cache:
                try:
                    issues = []
                    hh, _, _ = scan(target.read_text(encoding='utf-8-sig'),
                                    lambda *a: issues.append(a))
                    if any(item[-1] == 'INPUT' for item in issues):
                        emit(line, 'Q16', '无法完整解析锚点目标 ' + raw, 'INPUT')
                        return
                except (OSError, UnicodeError) as exc:
                    emit(line, 'Q16', '无法读取锚点目标 ' + str(exc), 'INPUT')
                    return
                self.anchors(target, hh)
            hits = self.cache[target][fragment]
            if hits != 1:
                uncertain = hits or fragment.startswith(('^', 'user-content-')) or any(
                    github(fragment) == github(a) for a in self.cache[target])
                emit(line, 'Q16', '锚点重复或渲染待查 ' + raw if uncertain else '找不到锚点 ' + raw,
                     'WARNING' if uncertain else 'ERROR')
            else:
                return target
        except ValueError as exc:
            emit(line, 'Q16', f'{exc} ({raw})')
        except OSError as exc:
            emit(line, 'Q16', str(exc), 'INPUT')

    def outline(self, hh, body, nav, short, emit):
        numbers = [0] * 7
        parent = [0] * 7
        seen, chapters = set(), {}
        previous = 0
        content = {i for i, _, kind in body if kind != 'heading'}
        if not hh and nav:
            emit(1, 'Q03', '导航没有可识别的标题', 'WARNING')
        if not nav and not any(l == 1 for _, l, _ in hh):
            emit(1, 'Q03', '缺少正文 H1')
        for pos, (i, depth, title) in enumerate(hh):
            if not nav and (depth > previous + 1 or depth > 4):
                emit(i, 'Q03', '标题跳级或超出正文 H4')
            previous = depth
            numbers[depth] += 1
            n = numbers[depth]
            numbers[depth + 1:] = [0] * (6 - depth)
            parent[depth] = i
            if depth == 1 and n > 1 and not nav:
                emit(i, 'Q03', '重复 H1')
            label = title
            if not nav and depth in (2, 3, 4):
                prefix = {2: chinese(n) + '、', 3: str(n) + '. ',
                          4: CIRCLED[n-1:n]}[depth]
                if depth == 3:
                    valid = re.match(str(n) + r'\.(?:\s|$)', title)
                else:
                    valid = prefix and title.startswith(prefix)
                if not valid:
                    emit(i, 'Q03', f'第 {depth} 级编号应为 {prefix or n}')
                label = re.sub(r'^(?:[零一二三四五六七八九十百]+、|\d+\.|[①-⑳])\s*', '', title)
                if depth == 2:
                    chapters[n] = 0
                elif depth == 3:
                    chapters[numbers[2]] = n
            if not re.sub(r'[*_~]', '', label).strip():
                emit(i, 'Q03', '标题内容为空')
            key = (parent[depth-1], label)
            if key in seen:
                emit(i, 'Q04', '同一父级下重复标题 ' + label, 'WARNING')
            seen.add(key)
            if re.fullmatch(r'(?:先看.*再看.*|把.+分开读|从哪里开始|怎么做|下一步|如何处理|注意事项)', label):
                emit(i, 'Q04', '标题可能缺少技术对象 ' + label, 'WARNING')
            end = hh[pos+1][0] if pos+1 < len(hh) else float('inf')
            if (pos+1 == len(hh) or hh[pos+1][1] <= depth) and not any(i < j < end for j in content):
                emit(i, 'Q03', '本节疑似没有内容', 'WARNING')
        if not nav:
            labels = [h for _, d, h in hh if d == 2]
            if labels[:2] != ['一、知识导读', '二、核心知识速览']:
                emit(1, 'Q05', '短条目请确认紧凑导读理由' if short else '核查导读与核心知识速览的顺序或缺失', 'WARNING')
        return chapters

    def check(self, path):
        def emit(i, rule, reason, level='ERROR'):
            self.report(path.relative_to(ROOT).as_posix(), i, rule, reason, level)

        try:
            text = path.read_text(encoding='utf-8-sig')
        except (OSError, UnicodeError) as exc:
            emit(1, 'Q03', '读取失败 ' + str(exc), 'INPUT')
            return
        hh, body, role = scan(text, emit)
        self.checked += 1
        self.anchors(path, hh)
        nav = path.relative_to(VAULT).parts[0] == '00-知识库导航' or role == 'navigation'
        chapters = self.outline(hh, body, nav, role == 'short', emit)
        nums = {chinese(k): k for k in range(1, 100)}
        current = 0
        first_grade = None
        links_to_grade_guide = False
        grade_guide_reference = False
        for i, raw, kind in body:
            if kind == 'heading' and re.match(r'^##\s', raw.lstrip()):
                current += 1
            line = INLINE.sub(' ', raw)
            for match in LINK.finditer(line):
                is_image = match[0].startswith('!')
                target = self.link(path, match[1], i, emit, image=is_image)
                if not is_image and target == GRADE_GUIDE:
                    links_to_grade_guide = True
            plain = LINK.sub(' ', line)
            if re.match(r'^ {0,3}\[[^\]]+\]:\s*<?[^\s>]*知识掌握等级说明\.md(?:[#?>\s]|$)',
                        unquote(plain)):
                grade_guide_reference = True
            if re.search(r'\[\[|\]\(|\]\[|^ {0,3}\[[^\]]+\]:|<(?i:img|a)\s|^\s*>.*(?:```|~~~)', plain):
                emit(i, 'Q16', '复杂链接、嵌套围栏或专用语法需复核', 'WARNING')
            if not nav and kind == 'text' and not raw.lstrip().startswith('>'):
                for ref in CHAPTER.finditer(plain):
                    if re.search(r'\]\([^)]*\)\s*的?\s*' + re.escape(ref[0]), line) or re.search(
                            r'(?:笔记|手册|原始依据|外文)[^。！？]*$|原实验\s*$', plain[:ref.start()]):
                        emit(i, 'Q16', '请核对跨文档引用 ' + ref[0], 'WARNING')
                        continue
                    for token in re.split('[、至～]', ref[1]):
                        k = int(token) if token.isdecimal() else nums.get(token)
                        if k not in chapters:
                            emit(i, 'Q16', '引用不存在的章 ' + token)
                        elif ref[2] and any(not 1 <= int(j) <= chapters[k] for j in re.split('[、至～]', ref[2])):
                            emit(i, 'Q16', '引用不存在的小节 ' + ref[0])
                for sec in re.finditer(r'本章第 *(\d+(?:[、～至]\d+)*) *节', plain):
                    if any(not 1 <= int(j) <= chapters.get(current, 0) for j in re.split('[、至～]', sec[1])):
                        emit(i, 'Q16', '本章小节不存在 ' + sec[0])
            if re.search(r'\*\*[A-D]\*\*(?!\s*记录)|(?:掌握等级|掌握要求|等级)[:： ]+[A-D](?![a-zA-Z]|\s*·)|(?<![A-Za-z])[A-D]\s+(?:必须|能够|了解)', plain):
                emit(i, 'Q13', '疑似不完整的等级标记，请核对', 'WARNING')
            for grade in re.finditer(r'(?<![a-zA-Z])([A-D])\s*·\s*([^\s*|，。；：、）)！!]*)', plain):
                if grade[2] != GRADES[grade[1]] or not grade[0].startswith(grade[1] + ' · '):
                    emit(i, 'Q13', '等级应为 ' + grade[1] + ' · ' + GRADES[grade[1]])
                elif first_grade is None:
                    first_grade = i
            if kind == 'text' and not raw.lstrip().startswith(('|', '>')):
                if len(plain.strip()) > 180:
                    emit(i, 'Q06', '长段落，核对因果和层次', 'WARNING')
                snippets = [x[2] for x in INLINE.finditer(raw)]
                flags = sum(len(re.findall(r'(?<!\S)--?[a-zA-Z]', x)) for x in snippets)
                commands = sum(bool(re.match(r'[a-zA-Z][\w.-]*\s+\S', x)) for x in snippets)
                if flags >= 4 or commands >= 3:
                    emit(i, 'Q08', '同段多命令或参数，核对归属', 'WARNING')
        if not nav and first_grade is not None and not links_to_grade_guide:
            if grade_guide_reference:
                emit(first_grade, 'Q13', '请复核引用式等级说明链接的实际用法和目标', 'WARNING')
            else:
                emit(first_grade, 'Q13', '使用掌握等级的正文须相对链接到统一等级说明')

    def run(self, files):
        try:
            for path in self.selected(files):
                self.check(path)
            if not self.checked and not self.counts['INPUT'] and not self.counts['ERROR']:
                self.report('vault', 1, 'Q03', '没有可检查的 Markdown', 'INPUT')
        except (OSError, ValueError, RecursionError) as exc:
            self.report('vault', 1, 'Q16', str(exc), 'INPUT')
        print(f"已检查 {self.checked}，跳过或未查 {self.skipped}，ERROR {self.counts['ERROR']}，"
              f"WARNING {self.counts['WARNING']}，INPUT {self.counts['INPUT']}")
        print('仅检查常规 Markdown。未访问外网，复杂嵌套、跨文引用、技术原义、等级匹配及实际阅读须另验。')
        return 2 if self.counts['INPUT'] else int(bool(self.counts['ERROR']))


if __name__ == '__main__':
    # Windows 管道默认编码可能与终端不同，统一诊断输出和帮助的编码。
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__, epilog='退出码 0 无确定错误，1 规则违规，2 输入或执行不完整。')
    parser.add_argument('--files', nargs='+', metavar='vault/路径.md', help='仓库相对路径，默认检查整个 vault')
    try:
        sys.exit(Check().run(parser.parse_args().files))
    except Exception as exc:
        # 运行环境或未预期的解析问题不能与规则违规混为一谈。
        print(f'INPUT 检查中断，结果不完整：{exc}', file=sys.stderr)
        sys.exit(2)
