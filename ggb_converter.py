import argparse
import io
import json
import os
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

# GeoGebra XML 模板

GEOGEBRA_XML_HEADER = '''<?xml version="1.0" encoding="utf-8"?>
<geogebra format="5.0" version="5.0" app="classic" platform="d">
<gui>
    <window width="1024" height="768" />
    <perspectives>
        <perspective id="tmp">
            <panes>
                <pane location="" divider="0.2" orientation="1" />
            </panes>
            <views>
                <view id="4" visible="false" inframe="false" stylebar="true"
                      location="1,1,1,1" size="400" window="100,100,600,400" />
                <view id="1" visible="true" inframe="false" stylebar="false"
                      location="1,1" size="600" window="100,100,600,400"
                      cursor="0" />
            </views>
            <toolbar show="true" items="0 77 73 62 | 1 501 67 , 5 19 , 72 75 76 | 2 15 45 , 18 65 , 7 37 | 4 3 8 9 , 13 44 , 58 , 47 | 16 51 64 , 70 | 10 34 53 11 , 24 20 22 , 21 23 | 55 56 57 , 12 | 38 49 50 | 30 29 54 32 31 33 | 17 26 62 73 | 40 41 42 , 27 28 35 , 6 | 69 | 80" position="1" help="false" />
            <input show="false" cmd="false" top="algebra" />
            <dockbar show="true" east="true" />
        </perspective>
    </perspectives>
    <labelingStyle val="1" />
    <font size="16" />
    <menuFont size="-1" />
    <tooltipLanguage val="" />
    <tooltipTimeout val="1500" />
    <graphicsSettings javaLatexFonts="false" />
    <toolbarPosition val="1" />
    <showToolBar val="true" />
    <showToolBarHelp val="false" />
    <showAlgebraInput val="true" />
    <showResetIcon val="false" />
    <showMenuBar val="true" />
    <allowStyleBar val="false" />
    <algebraInputPosition val="bottom" />
</gui>
<euclidianView>
    <viewNumber viewNo="1" />
    <coordSystem xZero="215" yZero="315" scale="50" yscale="50" />
    <evSettings axes="true" grid="false" gridIsBold="false" pointCapturing="3"
                rightAngleStyle="1" checkboxSize="26" gridType="3" />
    <bgColor r="255" g="255" b="255" />
    <axesColor r="0" g="0" b="0" />
    <gridColor r="192" g="192" b="192" />
    <lineStyle axes="1" grid="0" />
    <axis id="0" show="true" label="" unitLabel="" tickStyle="1" showNumbers="true" />
    <axis id="1" show="true" label="" unitLabel="" tickStyle="1" showNumbers="true" />
</euclidianView>
<algebraView>
    <mode val="1" />
</algebraView>
<kernel>
    <continuous val="false" />
    <usePathAndRegionParameters val="true" />
    <decimals val="2" />
    <angleUnit val="degree" />
    <algebraStyle val="0" coord="0" />
    <coordStyle val="0" />
</kernel>
<scripting blocked="false" disabled="false" />
<construction title="{title}" author="" date="">
{elements}
</construction>
</geogebra>'''

DEFAULTS_2D_XML = '''<?xml version="1.0" encoding="utf-8"?>
<geogebra format="5.0" version="5.0" app="classic" platform="d">
<construction title="" author="" date="">
</construction>
</geogebra>'''

DEFAULTS_3D_XML = DEFAULTS_2D_XML

JAVASCRIPT_JS = "// GeoGebra JavaScript"

THUMBNAIL_SVG = '''<?xml version="1.0" encoding="utf-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="200" height="150">
  <rect width="200" height="150" fill="white"/>
  <text x="100" y="80" text-anchor="middle" font-size="14" fill="#666">GeoGebra</text>
</svg>'''


# XML 元素生成器

def _color_attrs(r=0, g=0, b=0):
    return f'r="{r}" g="{g}" b="{b}"'


def _point_xml(label, x, y, color=(77, 77, 255), size=5, show_label=True):
    show = "true" if show_label else "false"
    cr, cg, cb = color
    return f'''    <element type="point" label="{xml_escape(label)}">
        <show object="true" label="{show}" />
        <objColor {_color_attrs(cr, cg, cb)} alpha="0" />
        <layer val="0" />
        <labelMode val="0" />
        <pointSize val="{size}" />
        <pointStyle val="0" />
        <coords x="{x}" y="{y}" z="1" />
    </element>'''


def _line_xml(label, p1, p2, color=(0, 0, 0)):
    cr, cg, cb = color
    return f'''    <element type="line" label="{xml_escape(label)}">
        <show object="true" label="true" />
        <objColor {_color_attrs(cr, cg, cb)} alpha="0" />
        <layer val="0" />
        <labelMode val="0" />
        <lineStyle thickness="2" type="0" typeHidden="1" opacity="178" />
        <outlyingIntersections val="false" />
        <keepTypeOnTransform val="true" />
        <command name="Line">
            <input a0="{xml_escape(p1)}" a1="{xml_escape(p2)}" />
            <output a0="{xml_escape(label)}" />
        </command>
    </element>'''


def _circle_xml(label, center, radius_or_point, color=(0, 100, 200)):
    cr, cg, cb = color
    # radius_or_point: 数字 → Circle(center, r)；字符串 → Circle(center, point)
    try:
        r_val = float(radius_or_point)
        cmd_name = "Circle"
        a1 = str(r_val)
    except (ValueError, TypeError):
        cmd_name = "Circle"
        a1 = str(radius_or_point)
    return f'''    <element type="conic" label="{xml_escape(label)}">
        <show object="true" label="true" />
        <objColor {_color_attrs(cr, cg, cb)} alpha="0" />
        <layer val="0" />
        <labelMode val="0" />
        <lineStyle thickness="2" type="0" typeHidden="1" opacity="178" />
        <command name="{cmd_name}">
            <input a0="{xml_escape(center)}" a1="{xml_escape(str(a1))}" />
            <output a0="{xml_escape(label)}" />
        </command>
    </element>'''


def _function_xml(label, expression, color=(204, 0, 0)):
    cr, cg, cb = color
    return f'''    <element type="function" label="{xml_escape(label)}">
        <show object="true" label="true" />
        <objColor {_color_attrs(cr, cg, cb)} alpha="0" />
        <layer val="0" />
        <labelMode val="0" />
        <lineStyle thickness="2" type="0" typeHidden="1" opacity="178" />
        <expression label="{xml_escape(label)}" exp="{xml_escape(expression)}" />
    </element>'''


def _segment_xml(label, p1, p2, color=(0, 0, 0)):
    cr, cg, cb = color
    return f'''    <element type="segment" label="{xml_escape(label)}">
        <show object="true" label="true" />
        <objColor {_color_attrs(cr, cg, cb)} alpha="0" />
        <layer val="0" />
        <labelMode val="0" />
        <lineStyle thickness="2" type="0" typeHidden="1" opacity="178" />
        <outlyingIntersections val="false" />
        <keepTypeOnTransform val="true" />
        <command name="Segment">
            <input a0="{xml_escape(p1)}" a1="{xml_escape(p2)}" />
            <output a0="{xml_escape(label)}" />
        </command>
    </element>'''


def _command_xml(label, cmd_name, inputs, elem_type="line"):
    """通用命令元素"""
    input_attrs = " ".join(f'a{i}="{xml_escape(str(v))}"' for i, v in enumerate(inputs))
    return f'''    <element type="{elem_type}" label="{xml_escape(label)}">
        <show object="true" label="true" />
        <objColor r="0" g="0" b="0" alpha="0" />
        <layer val="0" />
        <labelMode val="0" />
        <command name="{cmd_name}">
            <input {input_attrs} />
            <output a0="{xml_escape(label)}" />
        </command>
    </element>'''


# 解析器：命令行脚本 → XML 元素列表

def _parse_command_line(line: str) -> str | None:
    """
    将单行 GeoGebra 命令转换为 XML 元素字符串。
    支持：
      - 点：A = (1, 2)
      - 函数（任意变量）：f(x) = x^2 / R_col(u) = sin(u) / h(t) = t^2
      - Circle(A, 2) 或 c = Circle(A, 2)
      - Segment(A, B) 或 s = Segment(A, B)
      - Line(A, B) 或 g = Line(A, B)
      - 无参数命令：ClearConstruction() / UpdateConstruction()
      - 其他命令：作为通用命令处理
    """
    import re

    line = line.strip()
    if not line or line.startswith("#") or line.startswith("//"):
        return None  # 注释或空行

    def parse_args(s):
        """拆分逗号分隔参数（忽略括号内的逗号），空字符串返回空列表"""
        s = s.strip()
        if not s:
            return []
        depth, current, args = 0, [], []
        for ch in s:
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            if ch == ',' and depth == 0:
                args.append(''.join(current).strip())
                current = []
            else:
                current.append(ch)
        if current:
            args.append(''.join(current).strip())
        return args

    # ── 1. 无参数命令：ClearConstruction() / UpdateConstruction() ──────────────
    # 这类命令是运行时指令，不对应几何元素，直接忽略（返回 None 不报警告）
    no_arg_cmd = re.match(r'^([A-Za-z]\w*)\(\s*\)\s*$', line)
    if no_arg_cmd:
        cmd_name = no_arg_cmd.group(1)
        # 已知的运行时指令：静默跳过
        RUNTIME_CMDS = {
            "ClearConstruction", "UpdateConstruction", "RepaintingActive",
            "StartAnimation", "StopAnimation", "ZoomIn", "ZoomOut",
            "InitAxes", "SelectAll", "UnselectAll",
        }
        if cmd_name in RUNTIME_CMDS:
            return None  # 静默跳过，不报警告
        # 其他无参数命令：作为 GeoGebra 脚本命令保留（忽略即可）
        return None

    # ── 2. 点：A = (1, 2) ─────────────────────────────────────────────────────
    point_match = re.match(
        r'^([A-Za-z_]\w*)\s*=\s*\(\s*(-?\d+\.?\d*(?:e[+-]?\d+)?)\s*,'
        r'\s*(-?\d+\.?\d*(?:e[+-]?\d+)?)\s*\)$', line)
    if point_match:
        label = point_match.group(1)
        x, y = float(point_match.group(2)), float(point_match.group(3))
        return _point_xml(label, x, y)

    # ── 3. 函数（任意单变量）：f(x)=… / R_col(u)=… / h(t)=… ─────────────────
    # 标签可含下划线，变量名为单个标识符
    func_match = re.match(
        r'^([A-Za-z_]\w*)\(([A-Za-z_]\w*)\)\s*=\s*(.+)$', line)
    if func_match:
        label = func_match.group(1)
        var   = func_match.group(2)
        expr  = func_match.group(3).strip()
        # 生成 GeoGebra function 元素，表达式保留原始变量名
        return _function_xml(label, f"{label}({var}) = {expr}")

    # ── 4. 已知几何命令（有或无标签赋值，括号内有参数） ─────────────────────
    cmd_re = re.match(
        r'^(?:([A-Za-z_]\w*)\s*=\s*)?'
        r'(Circle|Segment|Line|Polygon|Vector|Ray|Arc|Ellipse|'
        r'Parabola|Hyperbola|Locus|Intersect|Midpoint|PerpendicularLine|'
        r'Tangent|Reflect|Rotate|Translate|Dilate|Mirror)\((.+)\)$',
        line, re.IGNORECASE)
    if cmd_re:
        label_part, cmd, args_str = cmd_re.group(1), cmd_re.group(2), cmd_re.group(3)
        args = parse_args(args_str)
        cmd_cap = cmd.capitalize()
        if not label_part:
            label_part = f"{cmd_cap[0].lower()}{abs(hash(line)) % 1000}"

        if cmd_cap == "Circle" and len(args) == 2:
            return _circle_xml(label_part, args[0], args[1])
        elif cmd_cap == "Segment" and len(args) == 2:
            return _segment_xml(label_part, args[0], args[1])
        elif cmd_cap == "Line" and len(args) == 2:
            return _line_xml(label_part, args[0], args[1])
        else:
            return _command_xml(label_part, cmd_cap, args)

    # ── 5. 其他赋值：label = SomeCommand(...) 或 label = 表达式 ──────────────
    assign_match = re.match(r'^([A-Za-z_]\w*)\s*=\s*(.+)$', line)
    if assign_match:
        label, rhs = assign_match.group(1), assign_match.group(2).strip()
        # 右侧是命令调用：SomeCmd(args)
        gen_cmd = re.match(r'^([A-Za-z]\w*)\((.+)\)$', rhs)
        if gen_cmd:
            cmd_name = gen_cmd.group(1)
            args = parse_args(gen_cmd.group(2))
            return _command_xml(label, cmd_name, args)
        # 纯表达式（数值、变量等）→ 当作 GeoGebra 数值/表达式元素
        return _function_xml(label, f"{label} = {rhs}")

    # ── 6. 无标签的命令调用（有参数）：SomeCmd(A, B) ─────────────────────────
    bare_cmd = re.match(r'^([A-Za-z_]\w*)\((.+)\)$', line)
    if bare_cmd:
        cmd_name = bare_cmd.group(1)
        args = parse_args(bare_cmd.group(2))
        auto_label = f"{cmd_name[0].lower()}{abs(hash(line)) % 1000}"
        return _command_xml(auto_label, cmd_name, args)

    print(f"  [警告] 无法解析该行，已跳过：{line!r}", file=sys.stderr)
    return None


# 格式转换：脚本 → geogebra.xml

def script_to_geogebra_xml(script_text: str, title: str = "GeoGebra Construction") -> str:
    """将命令行脚本文本转换为 geogebra.xml 内容。"""
    element_xmls = []
    for i, line in enumerate(script_text.splitlines(), 1):
        elem = _parse_command_line(line)
        if elem:
            element_xmls.append(elem)

    elements_str = "\n".join(element_xmls) if element_xmls else ""
    return GEOGEBRA_XML_HEADER.format(
        title=xml_escape(title),
        elements=elements_str,
    )


def json_to_geogebra_xml(json_data: dict) -> str:
    """将 JSON 描述转换为 geogebra.xml 内容。"""
    title = json_data.get("title", "GeoGebra Construction")
    elements = json_data.get("elements", [])
    element_xmls = []

    for elem in elements:
        t = elem.get("type", "").lower()
        label = elem.get("label", "obj")

        if t == "point":
            x = elem.get("x", 0)
            y = elem.get("y", 0)
            element_xmls.append(_point_xml(label, x, y))

        elif t in ("line", "segment"):
            p1 = elem.get("point1", "A")
            p2 = elem.get("point2", "B")
            if t == "segment":
                element_xmls.append(_segment_xml(label, p1, p2))
            else:
                element_xmls.append(_line_xml(label, p1, p2))

        elif t == "circle":
            center = elem.get("center", "A")
            radius = elem.get("radius", elem.get("point", "2"))
            element_xmls.append(_circle_xml(label, center, radius))

        elif t == "function":
            expr = elem.get("expression", "x")
            var = elem.get("var", "x")
            element_xmls.append(_function_xml(label, f"{label}({var}) = {expr}"))

        elif t == "vector":
            p1 = elem.get("from", elem.get("point1", "A"))
            p2 = elem.get("to", elem.get("point2", "B"))
            element_xmls.append(_command_xml(label, "Vector", [p1, p2]))

        else:
            cmd = elem.get("command", t.capitalize())
            args = elem.get("args", [])
            element_xmls.append(_command_xml(label, cmd, args))

    elements_str = "\n".join(element_xmls)
    return GEOGEBRA_XML_HEADER.format(
        title=xml_escape(title),
        elements=elements_str,
    )


# 打包为 .ggb（ZIP）

def build_ggb_bytes(geogebra_xml: str) -> bytes:
    """将 geogebra.xml 内容打包为 .ggb 文件字节。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("geogebra.xml", geogebra_xml.encode("utf-8"))
        zf.writestr("geogebra_defaults2d.xml", DEFAULTS_2D_XML.encode("utf-8"))
        zf.writestr("geogebra_defaults3d.xml", DEFAULTS_3D_XML.encode("utf-8"))
        zf.writestr("geogebra_javascript.js", JAVASCRIPT_JS.encode("utf-8"))
        zf.writestr("geogebra_thumbnail.svg", THUMBNAIL_SVG.encode("utf-8"))
    return buf.getvalue()


# 文件级别转换

SUPPORTED_EXTS = {".txt", ".ggscript", ".xml", ".json"}


def convert_file(input_path: Path, output_path: Path) -> bool:
    """
    转换单个文件为 .ggb。
    返回 True 表示成功，False 表示跳过或失败。
    """
    ext = input_path.suffix.lower()
    if ext not in SUPPORTED_EXTS:
        print(f"  [跳过] 不支持的文件类型：{input_path.name}")
        return False

    try:
        content = input_path.read_text(encoding="utf-8")
        title = input_path.stem

        if ext in (".txt", ".ggscript"):
            geogebra_xml = script_to_geogebra_xml(content, title=title)

        elif ext == ".xml":
            # 假定已经是完整的 geogebra.xml
            geogebra_xml = content

        elif ext == ".json":
            data = json.loads(content)
            geogebra_xml = json_to_geogebra_xml(data)

        else:
            return False

        ggb_bytes = build_ggb_bytes(geogebra_xml)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(ggb_bytes)
        print(f"  [✓] {input_path.name}  →  {output_path}")
        return True

    except Exception as e:
        print(f"  [✗] 转换失败 {input_path.name}：{e}", file=sys.stderr)
        return False


# 批量转换

def batch_convert(
    source: Path,
    output_dir: Path | None = None,
    recursive: bool = False,
) -> tuple[int, int]:
    """
    批量转换。
    source 可以是单个文件或目录。
    返回 (成功数, 总数)。
    """
    if source.is_file():
        candidates = [source]
    elif source.is_dir():
        pattern = "**/*" if recursive else "*"
        candidates = [
            p for p in source.glob(pattern)
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
        ]
        if not candidates:
            print(f"在 {source} 中未找到支持的文件（{', '.join(SUPPORTED_EXTS)}）")
            return 0, 0
    else:
        print(f"路径不存在：{source}", file=sys.stderr)
        return 0, 0

    total = len(candidates)
    succeeded = 0
    print(f"\n共找到 {total} 个文件，开始转换…\n")

    for inp in sorted(candidates):
        if output_dir:
            # 保留子目录结构（相对于 source）
            try:
                rel = inp.relative_to(source if source.is_dir() else source.parent)
            except ValueError:
                rel = Path(inp.name)
            out = output_dir / rel.with_suffix(".ggb")
        else:
            out = inp.with_suffix(".ggb")

        if convert_file(inp, out):
            succeeded += 1

    print(f"\n完成：{succeeded}/{total} 个文件转换成功。")
    return succeeded, total


# API：供其他脚本导入使用

def script_to_ggb_bytes(script_text: str, title: str = "Construction") -> bytes:
    """直接将脚本字符串转换为 .ggb 字节，方便集成调用。"""
    xml = script_to_geogebra_xml(script_text, title=title)
    return build_ggb_bytes(xml)


def json_to_ggb_bytes(json_data: dict) -> bytes:
    """直接将 JSON 字典转换为 .ggb 字节，方便集成调用。"""
    xml = json_to_geogebra_xml(json_data)
    return build_ggb_bytes(xml)


def xml_to_ggb_bytes(xml_text: str) -> bytes:
    """直接将 geogebra.xml 字符串转换为 .ggb 字节，方便集成调用。"""
    return build_ggb_bytes(xml_text)


# CLI 入口

def main():
    parser = argparse.ArgumentParser(
        description="批量将 GeoGebra 命令脚本转换为 .ggb 文件",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "source",
        help="输入文件或目录（支持 .txt / .ggscript / .xml / .json）",
    )
    parser.add_argument(
        "-o", "--output-dir",
        help="输出目录（默认与输入文件同目录）",
        default=None,
    )
    parser.add_argument(
        "-r", "--recursive",
        action="store_true",
        help="递归搜索子目录",
    )
    args = parser.parse_args()

    source = Path(args.source)
    output_dir = Path(args.output_dir) if args.output_dir else None

    batch_convert(source, output_dir=output_dir, recursive=args.recursive)


if __name__ == "__main__":
    main()
