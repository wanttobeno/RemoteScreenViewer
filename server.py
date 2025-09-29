import asyncio
import websockets
import base64
import json
import zlib
import gzip
from PIL import ImageGrab, ImageChops
import io
import threading
from http.server import HTTPServer, SimpleHTTPRequestHandler
import os
import time

class ScreenStreamer:
    def __init__(self):
        self.clients = set()
        self.compression_enabled = True
        self.last_screen = None
        self.full_frame_interval = 30  # 每30帧发送一次全帧
        self.frame_count = 0
        
    async def register(self, websocket):
        self.clients.add(websocket)
        print(f"Client connected, current: {len(self.clients)}")
        
    async def unregister(self, websocket):
        self.clients.remove(websocket)
        print(f"Client disconnected, current: {len(self.clients)}")
    
    async def send_to_clients(self, metadata, image_data):
        if self.clients:
            disconnected_clients = set()
            for client in self.clients:
                try:
                    # 先发送元数据（文本）
                    await client.send(json.dumps(metadata))
                    # 再发送图像数据（二进制）
                    await client.send(image_data)
                except websockets.exceptions.ConnectionClosed:
                    disconnected_clients.add(client)
            
            # 清理断开连接的客户端
            for client in disconnected_clients:
                self.clients.remove(client)
    
    def capture_screen_diff(self):
        """增量捕获屏幕"""
        try:
            # 1. 捕获屏幕并调整分辨率
            current_screen = ImageGrab.grab()
            original_width, original_height = current_screen.size
            new_width = original_width // 2
            new_height = original_height // 2
            current_screen = current_screen.resize((new_width, new_height))
            
            self.frame_count += 1
            
            # 2. 决定发送全帧还是差分帧
            send_full_frame = (
                self.last_screen is None or 
                self.frame_count % self.full_frame_interval == 0 or
                self.should_send_full_frame(current_screen)
            )
            
            if send_full_frame:
                # 发送全帧
                screen_data = self.compress_image_data(current_screen)
                metadata = {
                    'type': 'full',
                    'frame_type': 'full',
                    'resolution': f"{new_width}x{new_height}",
                    'timestamp': time.time(),
                    'frame_count': self.frame_count
                }
                self.last_screen = current_screen
                return metadata, screen_data
            else:
                # 发送差分帧
                return self.capture_diff_frame(current_screen, new_width, new_height)
                
        except Exception as e:
            print(f"Screen capture error: {e}")
            return None, None
    
    def should_send_full_frame(self, current_screen):
        """判断是否应该发送全帧"""
        if self.last_screen is None:
            return True
            
        # 计算屏幕变化程度
        diff = ImageChops.difference(current_screen, self.last_screen)
        bbox = diff.getbbox()
        
        if not bbox:
            # 无变化，继续使用差分
            return False
            
        # 计算变化区域比例
        changed_area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
        total_area = current_screen.width * current_screen.height
        change_ratio = changed_area / total_area
        
        # 如果超过70%的区域变化，发送全帧
        return change_ratio > 0.7
    
    def capture_diff_frame(self, current_screen, width, height):
        """捕获差分帧"""
        try:
            # 计算差异区域
            diff = ImageChops.difference(current_screen, self.last_screen)
            bbox = diff.getbbox()
            
            if not bbox:
                # 无变化，发送空差分
                metadata = {
                    'type': 'diff',
                    'frame_type': 'diff',
                    'x': 0, 'y': 0, 'width': 0, 'height': 0,
                    'resolution': f"{width}x{height}",
                    'timestamp': time.time(),
                    'frame_count': self.frame_count
                }
                return metadata, b''
            
            # 扩展边界，避免压缩伪影
            padding = 2
            x1 = max(0, bbox[0] - padding)
            y1 = max(0, bbox[1] - padding)
            x2 = min(width, bbox[2] + padding)
            y2 = min(height, bbox[3] + padding)
            
            # 裁剪变化区域
            changed_region = current_screen.crop((x1, y1, x2, y2))
            
            # 压缩区域数据
            region_data = self.compress_image_data(changed_region)
            
            metadata = {
                'type': 'diff',
                'frame_type': 'diff',
                'x': x1, 'y': y1, 
                'width': x2 - x1, 'height': y2 - y1,
                'resolution': f"{width}x{height}",
                'timestamp': time.time(),
                'frame_count': self.frame_count
            }
            
            self.last_screen = current_screen
            return metadata, region_data
            
        except Exception as e:
            print(f"Diff capture error: {e}")
            return None, None
    
    def compress_image_data(self, image):
        """压缩图像数据"""
        try:
            # 转换为JPEG
            img_buffer = io.BytesIO()
            image.save(img_buffer, format='JPEG', quality=30, optimize=True)
            raw_data = img_buffer.getvalue()
            
            # GZIP压缩
            if self.compression_enabled:
                compressed_data = gzip.compress(raw_data)
            else:
                compressed_data = raw_data
                
            return compressed_data
            
        except Exception as e:
            print(f"Image compression error: {e}")
            return None
    
    async def broadcast_screen(self):
        """广播屏幕数据到所有客户端"""
        while True:
            if self.clients:
                metadata, image_data = self.capture_screen_diff()
                if metadata and image_data:
                    await self.send_to_clients(metadata, image_data)
            
            # 控制帧率
            await asyncio.sleep(0.05)  # ~20fps

# 创建全局流实例
streamer = ScreenStreamer()

async def websocket_handler(websocket):
    """WebSocket处理器"""
    await streamer.register(websocket)
    try:
        # 发送连接成功消息
        await websocket.send(json.dumps({
            'type': 'connected',
            'message': 'WebSocket connection established'
        }))
        
        # 保持连接，等待服务器推送数据
        await websocket.wait_closed()
        
    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        await streamer.unregister(websocket)

# HTTP文件服务
class CORSHTTPRequestHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
        super().end_headers()
    
    def do_GET(self):
        # 默认指向index.html
        if self.path == '/':
            self.path = '/index.html'
        return super().do_GET()

def start_http_server(port=8000):
    """启动HTTP静态文件服务"""
    web_dir = os.path.join(os.path.dirname(__file__), 'web')
    os.makedirs(web_dir, exist_ok=True)
    
    os.chdir(web_dir)
    server = HTTPServer(('0.0.0.0', port), CORSHTTPRequestHandler)
    print(f"HTTP server started: http://localhost:{port}")
    server.serve_forever()

async def main():
    # 启动WebSocket服务
    async with websockets.serve(websocket_handler, "0.0.0.0", 8765):
        print("WebSocket server started: ws://localhost:8765")
        
        # 在后台启动屏幕广播
        asyncio.create_task(streamer.broadcast_screen())
        
        # 保持服务运行
        await asyncio.Future()

if __name__ == "__main__":
    # 在单独线程中启动HTTP服务
    http_thread = threading.Thread(target=start_http_server, daemon=True)
    http_thread.start()
    
    # 启动WebSocket服务
    asyncio.run(main())