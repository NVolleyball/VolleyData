"""通过 SSH 转发使用的项目审阅服务；仅依赖 Python 标准库。"""
import argparse
import html
import json
import mimetypes
import os
from pathlib import Path
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    """同目录替换，避免中断留下半个 JSON。"""
    path = Path(path)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def relative_path(value):
    path = Path(value)
    if not value or path.is_absolute() or ".." in path.parts:
        raise ValueError("必须是报告目录内的相对路径")
    return path


def byte_range(value, size):
    """只支持浏览器播放使用的单段 Range；无效范围返回 416。"""
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", value)
    if not match or not any(match.groups()) or size == 0:
        raise ValueError("无效 Range")
    first, last = match.groups()
    if first:
        start, end = int(first), min(int(last), size - 1) if last else size - 1
    else:
        length = int(last)
        if length == 0:
            raise ValueError("无效后缀范围")
        start, end = max(0, size - length), size - 1
    if start >= size or start > end:
        raise ValueError("范围超出文件")
    return start, end


class ReviewServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, registry):
        self.registry = Path(registry)
        # 同时写审批时保持读取版本、检查版本、替换文件在同一临界区。
        import threading
        self.save_lock = threading.Lock()
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "VolleyReview/1"

    def reply(self, status, data, content_type="application/json; charset=utf-8", extra=None):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def permitted_host(self):
        host = self.headers.get("Host", "")
        return host in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

    def route(self):
        path = unquote(urlsplit(self.path).path)
        parts = path.split("/", 3)
        if len(parts) < 4 or parts[1] not in {"r", "api"}:
            raise FileNotFoundError("无此入口")
        reports = read_json(self.server.registry)
        report = reports[parts[2]]
        return parts[1], parts[3], report

    def approval(self, report):
        return Path(report["root"]) / relative_path(report["approval"])

    def approval_state(self, path):
        if not path.exists():
            return {"document": None, "revision": None}
        stat = path.stat()
        return {"document": read_json(path), "revision": f"{stat.st_mtime_ns}:{stat.st_size}"}

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            if not self.permitted_host():
                return self.reply(403, {"error": "请使用 localhost 或 127.0.0.1 和服务端口"})
            path = urlsplit(self.path).path
            if path == "/health":
                return self.reply(200, {"service": "volley-review", "reports": list(read_json(self.server.registry))})
            if path == "/":
                reports = read_json(self.server.registry)
                links = "".join(f'<li><a href="/r/{key}/{html.escape(r["entry"], quote=True)}">{html.escape(r["title"])}</a></li>' for key, r in reports.items())
                page = '<!doctype html><meta charset="utf-8"><title>VolleyData 审阅</title><style>body{font:18px/1.8 system-ui;max-width:900px;margin:60px auto;padding:20px}a{color:#1765ae}li{margin:16px 0}</style><h1>VolleyData 审阅</h1><p>图片与视频来自远程工作区；支持按需播放和远程保存。</p><ul>' + links + '</ul>'
                return self.reply(200, page.encode(), "text/html; charset=utf-8")
            if path == "/_review/client.js":
                return self.send_file(Path(__file__).with_name("client.js"))
            kind, subpath, report = self.route()
            if kind == "api" and subpath == "approval":
                with self.server.save_lock:
                    return self.reply(200, self.approval_state(self.approval(report)))
            if kind != "r":
                raise FileNotFoundError("无此入口")
            # 报告由 agent 显式注册；允许其符号链接复用共享录像，但拒绝 URL 穿越。
            target = Path(report["root"]) / relative_path(subpath)
            if target.is_dir():
                if not urlsplit(self.path).path.endswith("/"):
                    return self.reply(302, {}, extra={"Location": urlsplit(self.path).path + "/"})
                target = target / "index.html"
            return self.send_file(target)
        except (FileNotFoundError, KeyError):
            self.reply(404, {"error": "报告或文件不存在"})
        except ValueError as error:
            self.reply(400, {"error": str(error)})
        except (BrokenPipeError, ConnectionResetError):
            pass  # 浏览器跳转视频或关闭页面时正常中断读取。
        except OSError as error:
            self.reply(500, {"error": str(error)})

    def send_file(self, path):
        with path.open("rb") as stream:
            stat = os.fstat(stream.fileno())
            size = stat.st_size
            start, end, status = 0, size - 1, 200
            if self.headers.get("Range"):
                try:
                    start, end = byte_range(self.headers["Range"], size)
                except ValueError:
                    return self.reply(416, {"error": "不可满足的读取范围"}, extra={"Content-Range": f"bytes */{size}"})
                status = 206
            self.send_response(status)
            self.send_header("Content-Type", mimetypes.guess_type(str(path))[0] or "application/octet-stream")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(max(0, end - start + 1)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            stream.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                block = stream.read(min(256 * 1024, remaining))
                if not block:
                    break
                self.wfile.write(block)
                remaining -= len(block)

    def do_POST(self):
        try:
            origin = self.headers.get("Origin")
            if not self.permitted_host() or origin != "http://" + self.headers.get("Host", ""):
                return self.reply(403, {"error": "仅接受审阅页面的同源保存"})
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.reply(415, {"error": "保存内容必须为 JSON"})
            kind, subpath, report = self.route()
            if kind != "api" or subpath != "approval":
                raise FileNotFoundError()
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2 * 1024 * 1024:
                return self.reply(413, {"error": "审批内容为空或超过 2 MiB"})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or not isinstance(payload.get("document"), dict) or "revision" not in payload:
                raise ValueError("保存内容需含 document 对象和 revision")
            path = self.approval(report)
            with self.server.save_lock:
                current = self.approval_state(path)
                if payload["revision"] != current["revision"]:
                    return self.reply(409, {"error": "远程记录已有新版本，请保留本地草稿后重新打开页面"})
                write_json(path, payload["document"])
                return self.reply(200, self.approval_state(path))
        except (FileNotFoundError, KeyError):
            self.reply(404, {"error": "报告不存在或未配置保存位置"})
        except (ValueError, TypeError) as error:
            self.reply(400, {"error": str(error)})
        except OSError as error:
            self.reply(500, {"error": str(error)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True, help="运行目录内的报告注册表 JSON")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("register", help="注册或更新报告；运行中服务自动读取新注册表")
    add.add_argument("id")
    add.add_argument("--root", type=Path, required=True)
    add.add_argument("--title", required=True)
    add.add_argument("--entry", default="review/index.html")
    add.add_argument("--approval", help="可选：允许写入的唯一审批 JSON，相对于报告根目录")
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=18765)
    args = parser.parse_args()
    if args.command == "register":
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.id):
            parser.error("id 只能含字母、数字、下划线和短横线")
        root = args.root.resolve(strict=True)
        entry = relative_path(args.entry)
        if not (root / entry).is_file():
            parser.error("入口文件不存在")
        report = {"root": str(root), "title": args.title, "entry": str(entry)}
        if args.approval:
            approval = root / relative_path(args.approval)
            try:
                approval.resolve().relative_to(root)
            except ValueError:
                parser.error("审批必须保存到报告目录内的真实路径")
            if not approval.parent.is_dir():
                parser.error("审批必须保存到报告目录内的真实路径")
            report["approval"] = args.approval
        reports = read_json(args.registry) if args.registry.exists() else {}
        reports[args.id] = report
        args.registry.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.registry, reports)
        print(f"已注册 {args.id}: /r/{args.id}/{entry}")
    else:
        read_json(args.registry)
        with ReviewServer(("127.0.0.1", args.port), args.registry) as server:
            print(f"审阅服务 http://127.0.0.1:{server.server_port}/ （仅通过本机或 SSH 转发访问）", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
