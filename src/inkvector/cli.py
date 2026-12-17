"""Command-line interface."""

import argparse
import json
import sys
from zipfile import BadZipFile

from lxml.etree import XMLSyntaxError

from . import embed, extract, verify


def main(argv=None):
    parser = argparse.ArgumentParser(prog="inkvector", description="提取纯黑笔迹并嵌入 Word")
    commands = parser.add_subparsers(required=True, dest="command")
    photo = commands.add_parser("extract", help="提取 PNG 与 SVG")
    photo.add_argument("source", help="裁好的纸面照片")
    photo.add_argument("-o", "--output-dir", required=True, help="输出目录")
    photo.add_argument("--remove-red-stamp", action="store_true", help="抑制红色印迹")
    photo.add_argument("--remove-hline", action="store_true", help="抑制近水平长线")
    photo.add_argument("--ppi", type=int, default=600, help="回退位图分辨率，默认 600")
    word = commands.add_parser("embed", help="嵌入新 DOCX，保留源文档")
    word.add_argument("source", help="原始 DOCX")
    word.add_argument("--sig-png", required=True)
    word.add_argument("--sig-svg", required=True)
    word.add_argument("-o", "--output", required=True, help="新的 DOCX 路径")
    word.add_argument("--anchor-text", default="签字", help="正文或表格中的关键词，默认“签字”")
    word.add_argument("--occurrence", type=int, help="第几个匹配段落，从 1 开始")
    word.add_argument("--x-mm", type=float, default=0, help="相对列左边界向右偏移的毫米数")
    word.add_argument("--y-mm", type=float, default=0, help="相对段落顶端向下偏移的毫米数")
    for sub in (photo, word):
        sub.add_argument("--height-mm", type=float, default=9, help="图片高度，默认 9 毫米")
    check = commands.add_parser("verify", help="检查 Inkvector 输出并打印 JSON")
    check.add_argument("path", help="PNG、SVG 或 DOCX")
    opts = vars(parser.parse_args(argv))
    command = opts.pop("command")
    try:
        if command == "extract":
            print(*extract(**opts), sep="\n")
        elif command == "embed":
            print(embed(**opts))
        else:
            print(json.dumps(verify(**opts)))
    except (ValueError, OSError, BadZipFile, XMLSyntaxError) as error:
        print(f"inkvector: {error}", file=sys.stderr)
        return 1
    return 0
