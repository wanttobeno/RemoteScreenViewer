
### Remote Screen Viewer


fork Form [远程桌面查看软件py版v1.0 by ashi876] (https://www.52pojie.cn/thread-2063355-1-1.html)


```
1、ws方式实时传输画面，可选高中低画质。

2、支持手机和电脑浏览

3、传输数据取消编码，节省带宽,提高传输速度。

4、对传输数据压缩,       节省带宽 提高传输速度。

5、增量传输，               节省带宽 提高传输速度。

6、http访问端口8000
```

#### [server.py](server.py)

```py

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
```



