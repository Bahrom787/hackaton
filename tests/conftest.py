"""pytest работает только на синтетике: исходные данные организаторов тестам не нужны и не открываются."""
import os

os.environ["DEMO_MODE"] = "1"
os.environ["DATA_DIR"] = ""

# эти проверки запускаются отдельно, при работающем сервере
collect_ignore = ["smoke_test.py", "ui_test.py", "ui_responsive_test.py"]
