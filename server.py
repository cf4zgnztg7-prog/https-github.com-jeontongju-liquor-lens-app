import http.server
import socketserver
import os
import json
import base64
import subprocess
import tempfile
import re
import socket
import shutil

PORT = int(os.environ.get("PORT", "8080"))
DIRECTORY = os.environ.get("APP_DIR", os.path.dirname(os.path.abspath(__file__)))
MAX_POST_BYTES = 20 * 1024 * 1024  # 20MB


def get_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))
        IP = s.getsockname()[0]
    except Exception:
        IP = '127.0.0.1'
    finally:
        s.close()
    return IP


def resolve_gsk_bin():
    candidates = [
        os.environ.get("GSK_BIN", "").strip(),
        shutil.which("gsk") or "",
        os.path.expanduser("~/Library/Application Support/gensparkaio/spaces/gencode/gsk/bin/gsk"),
    ]
    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


class AppHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIRECTORY, **kwargs)

    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        super().end_headers()

    def _send_json(self, status_code, payload):
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.end_headers()
        self.wfile.write(json.dumps(payload, ensure_ascii=False).encode('utf-8'))

    def do_OPTIONS(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        if self.path != '/api/analyze-liquor':
            self.send_response(404)
            self.end_headers()
            return

        raw_path = None
        tmp_jpg_path = None
        try:
            content_length = int(self.headers.get('Content-Length', 0))
            if content_length <= 0 or content_length > MAX_POST_BYTES:
                self._send_json(400, {"error": "invalid_payload_size", "message": "요청 크기가 올바르지 않습니다."})
                return

            post_data = self.rfile.read(content_length)
            body = json.loads(post_data.decode('utf-8'))
            image_data = body.get('image', '')
            hint_name = body.get('hintName', '')

            if not image_data:
                self._send_json(400, {"error": "missing_image", "message": "이미지 데이터가 없습니다."})
                return

            gsk_bin = resolve_gsk_bin()
            if not gsk_bin:
                # 외부 비전 CLI가 없는 환경에서는 클라이언트가 즉시 온디바이스 OCR로 전환하도록 503 반환
                self._send_json(503, {"error": "vision_cli_unavailable", "message": "서버 비전 CLI가 설치되어 있지 않아 브라우저 OCR로 전환합니다."})
                return

            # 1. 이미지 저장 및 (가능한 경우) JPEG 1280px 고속 변환
            if ',' in image_data:
                image_data = image_data.split(',', 1)[1]

            img_bytes = base64.b64decode(image_data)
            with tempfile.NamedTemporaryFile(suffix='.raw', delete=False) as tmp_raw:
                tmp_raw.write(img_bytes)
                raw_path = tmp_raw.name

            tmp_path = raw_path
            sips_bin = shutil.which("sips")
            if sips_bin:
                tmp_jpg_path = raw_path + ".jpg"
                conv_cmd = [sips_bin, "-s", "format", "jpeg", "-Z", "1280", raw_path, "--out", tmp_jpg_path]
                subprocess.run(conv_cmd, capture_output=True, check=False)
                if os.path.exists(tmp_jpg_path):
                    tmp_path = tmp_jpg_path

            instruction = (
                "사진 속 술병/캔/박스 표면에 인쇄된 실제 텍스트와 로고를 매우 정밀하게 판독하세요.\n"
                "절대로 다른 술 이름을 상상하거나 지어내지 말고, 오직 사진에 실제로 찍혀있는 브랜드명과 라벨 텍스트만을 바탕으로 판독하세요.\n"
                "반드시 오직 단 하나의 순수 JSON만 출력하세요 (설명, 마크다운, 인사말 절대 금지):\n"
                "{\n"
                "  \"name\": \"사진에서 확인된 실제 정확한 술 이름 (예: 라벨의 브랜드와 제품명 그대로)\",\n"
                "  \"category\": \"실제 주종 및 원산지\",\n"
                "  \"isLimited\": false,\n"
                "  \"salesRank\": \"🏆 [공인 랭킹] 공식 평가 순위\",\n"
                "  \"abv\": \"라벨에 적힌 알코올 도수 (예: 16.5% 또는 40%)\",\n"
                "  \"localPrice\": \"현지/출고가/편의점 가격\",\n"
                "  \"marketPrice\": \"국내 대형마트/바틀샵 실거래가\",\n"
                "  \"dutyOrResellPrice\": \"면세점/글로벌 시세\",\n"
                "  \"restaurantPrice\": \"식당/호프집/주점/바 판매가\",\n"
                "  \"trend\": \"실시간 인기 및 유통 현황\",\n"
                "  \"whereToBuy\": \"실제 구매 가능한 유통 채널\",\n"
                "  \"tasteDesc\": \"해당 주류의 실제 테이스팅 풍미와 맛 특징.\",\n"
                "  \"sweet\": \"3/5\", \"sour\": \"2/5\", \"body\": \"3/5\", \"scent\": \"4/5\",\n"
                "  \"foods\": [\"어울리는 추천 안주 3가지\"]\n"
                "}"
            )

            cmd = [gsk_bin, "understand_images", "-i", tmp_path, "-r", instruction]
            print(f"[AI Vision] Calling {gsk_bin} with image {tmp_path} (size: {os.path.getsize(tmp_path)} bytes)")
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            print(f"[AI Vision] Return code: {proc.returncode}")
            if proc.returncode != 0:
                print(f"[AI Vision ERROR] Stderr: {proc.stderr[:300]}")
                print(f"[AI Vision ERROR] Stdout: {proc.stdout[:300]}")
            else:
                print(f"[AI Vision SUCCESS] Output length: {len(proc.stdout)}")

            response_json = {}
            if proc.returncode == 0:
                try:
                    raw_out = json.loads(proc.stdout)
                    ai_text = raw_out.get("data", {}).get("results", [{}])[0].get("result", "")
                except Exception:
                    ai_text = proc.stdout

                match = re.search(r'\{.*\}', ai_text, re.DOTALL)
                if match:
                    try:
                        response_json = json.loads(match.group(0))
                    except Exception:
                        pass

                # 순수 JSON 파싱이 안 된 경우 임의 시세를 지어내지 않고 식별된 이름·주종만 반환하여 프론트 DB와 정확히 매칭
                if not response_json or "name" not in response_json:
                    name_m = re.search(r'정확한 술 이름[:\*]*\s*([^\n\r]+)', ai_text)
                    cat_m = re.search(r'주종[:\*]*\s*([^\n\r]+)', ai_text)
                    detected_name = name_m.group(1).replace('**', '').strip() if name_m else ""
                    detected_cat = cat_m.group(1).replace('**', '').strip() if cat_m else ""
                    if detected_name:
                        response_json = {
                            "name": detected_name,
                            "category": detected_cat or "식별된 주류"
                        }

            if not response_json or "name" not in response_json:
                if hint_name and not re.match(r'^(camera_shot|image|test_shot|photo|img_|pxl_|100000)', hint_name, re.I):
                    response_json = {"name": hint_name, "category": "식별된 주류"}
                else:
                    response_json = {
                        "error": "not_detected",
                        "message": "사진 속 술병 라벨 글자가 선명하지 않습니다. 라벨을 더 밝고 가까이 촬영해주세요."
                    }

            self._send_json(200, response_json)

        except Exception as e:
            self._send_json(500, {"error": str(e)})
        finally:
            for p in (raw_path, tmp_jpg_path):
                if p and os.path.exists(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass


class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    ip = get_ip()
    print("=" * 60)
    print(f"🍶 전통주 고문서 & 글로벌 술렌즈 (현지가/국내가/면세가/한정판) 가동")
    print(f" - Root:   {DIRECTORY}")
    print(f" - Local:  http://localhost:{PORT}")
    print(f" - Mobile: http://{ip}:{PORT}")
    print("=" * 60)
    with ThreadedTCPServer(("", PORT), AppHandler) as httpd:
        httpd.serve_forever()
