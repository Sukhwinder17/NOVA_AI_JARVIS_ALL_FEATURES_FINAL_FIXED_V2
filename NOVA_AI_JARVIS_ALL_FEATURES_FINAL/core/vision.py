from __future__ import annotations
import base64, io
from PIL import ImageGrab
from . import config

def capture_screen():
    return ImageGrab.grab(all_screens=True)

def capture_active_window():
    """Capture the visible foreground window on Windows, not every monitor."""
    import win32gui
    import win32process
    import os
    hwnd = win32gui.GetForegroundWindow()
    if not hwnd or not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
        raise RuntimeError("No visible foreground window. Open the application you want to analyze.")
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    if pid == os.getpid():
        raise RuntimeError("NOVA is still in front. Switch to another application and press Ctrl+Shift+F8.")
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    import win32api
    import win32con
    vx = win32api.GetSystemMetrics(win32con.SM_XVIRTUALSCREEN)
    vy = win32api.GetSystemMetrics(win32con.SM_YVIRTUALSCREEN)
    vw = win32api.GetSystemMetrics(win32con.SM_CXVIRTUALSCREEN)
    vh = win32api.GetSystemMetrics(win32con.SM_CYVIRTUALSCREEN)
    box = (max(left, vx), max(top, vy), min(right, vx+vw), min(bottom, vy+vh))
    if box[2] <= box[0] or box[3] <= box[1]:
        raise RuntimeError("The foreground window is outside the visible desktop.")
    return ImageGrab.grab(bbox=box, all_screens=True)

def analyze_screen(question: str = 'Explain what is visible on my screen and what I should do next.', image=None) -> str:
    if not config.GROQ_API_KEY: return 'Groq vision is not configured.'
    img=(image if image is not None else capture_screen()).convert('RGB')
    buf=io.BytesIO(); img.save(buf,format='JPEG',quality=82)
    data='data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode()
    from openai import OpenAI
    client=OpenAI(api_key=config.GROQ_API_KEY,base_url=config.GROQ_BASE_URL,timeout=45)
    r=client.chat.completions.create(model=config.GROQ_VISION_MODEL,messages=[{'role':'user','content':[{'type':'text','text':question},{'type':'image_url','image_url':{'url':data}}]}],max_tokens=1200)
    return r.choices[0].message.content or 'I could not read the screen.'
