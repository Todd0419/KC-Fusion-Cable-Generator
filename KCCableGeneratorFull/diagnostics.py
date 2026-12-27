"""Reportable UI errors, without logs or CAD data collection."""
from contextlib import contextmanager
import re
CODE={
'DOC01':('文件模式','用副本轉為 Hybrid 並開啟設計歷程。'),
'DOC02':('根元件／時間軸','啟用根元件；將時間軸移到末端並處理待捕捉位置。'),
'REF01':('文件或參照已變更','重新選取或預覽。'),
'ENV01':('找不到 Python','安裝 Python 3.12 x64，再跑 01_Setup_Dependencies.cmd。'),
'ENV02':('Python 無法啟動','請在本版資料夾執行 01_Setup_Dependencies.cmd 修復，再跑 02_Check_Install.cmd。'),
'ENV03':('計算程序結束','請在本版資料夾執行 01_Setup_Dependencies.cmd 修復，再跑 02_Check_Install.cmd。'),
'SEL-A':('A 端接頭辨識','確認 A 端料號和選面。'),
'SEL-B':('B 端接頭辨識','確認 B 端料號和選面。'),
'SEL01':('接頭選取','選兩個不同的板座。'),
'CFG01':('走線設定','依原因修改指定欄位。'),
'RTE01':('無法算出中心線','依原因調整轉彎或路徑。'),
'RTE02':('路徑計算逾時','先減少必經點或避障件再試。'),
'RTE03':('計算回傳異常','重新開啟線束指令再試。'),
'VIS01':('繪製預覽','若已有長度和孔位，可核對後勾選繼續。'),
'VIS02':('尚未確認預覽','重做預覽，再確認長度和孔位。'),
'JOB01':('排程或命令','結束其他命令後重試。'),
'STP01':('建立／回讀 STEP','保留代碼和原因，無須傳整機。'),
'STP02':('預覽與實體不符','未套用。重新預覽再試。'),
'IMP01':('Fusion 匯入暫存 STEP','先在副本重試，保留代碼和原因。'),
'OEM01':('Generic 6S 原廠接頭匯入','確認安裝檔完整；原設計未新增線束。'),
'APP01':('套用線束','先確認目前線束狀態，不要反覆按生成。'),
'APP11':('建立線束元件 Matrix3D','保留錯誤代碼，勿反覆生成。'),
'APP12':('加入線束實體 BaseFeature','保留錯誤代碼，勿反覆生成。'),
'APP13':('接頭原廠外殼座標','保留錯誤代碼，勿反覆生成。'),
'APP14':('建立原廠接頭元件 Matrix3D','保留錯誤代碼，勿反覆生成。'),
'APP15':('回讀原廠接頭姿態與孔位','保留錯誤代碼，勿反覆生成。'),
'APP02':('套用後檢查','檢查原線束和兩端參照後再試。'),
'LOAD02':('新版命令 ID 重複','停止舊的 HarnessLite 項目、完全結束 Fusion，再只載入一個新版。'),
'LOAD01':('增益集載入','確認只啟用一個 HarnessLite 版本。'),
}
class Fault(ValueError):
    def __init__(self,code,cause):
        self.code=code
        s=re.sub(r"(?:[A-Za-z]:[\\/]|\\\\)[^\r\n<>\"|]*","[本機路徑已省略]",str(cause))
        self.detail=" ".join(s.split())[:420] or "未回傳細節。"
        stage,hint=CODE[code]
        super().__init__(f"HL1.6/{code}｜{stage}\n{self.detail}\n下一步：{hint}")

def show(code,cause):
    return str(cause if isinstance(cause,Fault) else Fault(code,cause))

def require(condition,code,message):
    if not condition:raise Fault(code,message)

@contextmanager
def phase(code):
    try:yield
    except Fault:raise
    except Exception as e:raise Fault(code,e) from e
