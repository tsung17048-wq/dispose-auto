"""python pack.py 輸出.zip：把程式打包給用戶（含目前這份門檻）。"""
import os, shutil, sys, zipfile
H = os.path.dirname(os.path.abspath(__file__))
F = ['啟動預警.bat', 'app.py', 'evaluate.py', 'quotes.py', 'index.html', 'panel.css', 'panel.js', 'README.md', 'test_watch.py']
with zipfile.ZipFile(sys.argv[1], 'w', zipfile.ZIP_DEFLATED) as z:
    for f in F: z.write(os.path.join(H, f), '盤中處置預警/' + f)
    z.write(os.path.join(H, '..', 'dispose', 'data', 'app', 'watch.json'), '盤中處置預警/watch.json')
