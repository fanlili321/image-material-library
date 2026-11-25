"""
批量补充出处（source）和更新时间到已有素材
token → (source, updated_at)
"""
import sqlite3, os, re

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'library.db')

def clean(s):
    """去掉括号、多余空白、待更新提示"""
    s = s.strip().strip('（）()').strip()
    s = re.sub(r'[，,]\s*图片待更新.*', '', s)
    s = re.sub(r'[，,]\s*右侧图片待更新.*', '', s)
    s = re.sub(r'[，,]\s*二维码.*', '', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s

# token → (出处, 更新日期)  日期空串表示不覆盖
SOURCE_MAP = {
    # ── 图片素材（第一个表）──────────────────────────────────────────────
    "XxXYbWqZgo1KTPxXjiQca5ocnbe": ("主号文章插图模版——图表&表格 202602.key 第8页", "2026-02-10"),
    "OPNcbTvHMo7AnwxrwMRcOQvNnUf": ("投顾组合投资者越跌越买-2026.2.sketch", "2026-02-05"),
    "XHBibv2MCoFpELxsq4ZcFuWinYg": ("申购、净申购走势图.key", "2025-08-06"),
    "Yke8bBpfto6Auwx87J4cnOR9n8T": ("", "2025-11-13"),
    "B9fZbH738osQjcxo89PchXU4njh": ("", "2026-04-13"),
    "YCtZbc5xdoQzokxdwJzcz6qynmb": ("", ""),
    "IvrNbzNnYoAi7SxNh8ucE5qCnF0": ("", "2026-02-06"),
    "OHxNbaJFxoao3cxtf5Jc3L3AnAb": ("主号文章插图模版——图表&表格 20260409.key", "2026-04-09"),
    "F2dPblBbwovvwXx7G2mcYsHnnBf": ("主号文章插图模版——图表&表格 20260409.key 第1-2页", "2026-04-09"),
    "EKeZbbvImoKVptxU2i8c5fFBnrd": ("第277期直播", "2023-11-21"),
    "B9zLbuUOEozU2XxaQhZcir6Sn5d": ("主动优选调仓前后各风格持仓占比（2023年8月）.key", "2023-08-15"),
    "CgZtbBeI3o3gDyx543Kcsoi1nuQ": ("微笑曲线——中证全指、全指医药.key", "2023-08-08"),
    "Nbo5bnesPoNssCx4BDAc76m7nuc": ("A股风格轮动、大小盘轮动.key", "2023-05-30"),
    "D10ObC2cWo6FIJxYtlOcDwEmnpf": ("", "2024-08-12"),
    "GY2db7y1VoR61Yx7Ultc2tBwnif": ("5个组合投顾费.key", "2023-05-17"),
    "Mr2Ub5s84oDBfqxTGBPc4YYsnSc": ("5个组合投顾费.key", "2023-05-17"),
    "HA1MbyNPLoYV4TxIrs8cnEmCn0e": ("5个组合投顾费.key", "2023-05-17"),
    "Rfohb61DOozUcCxokxgcP04wnle": ("第252期直播 美股会进入经济衰退吗", "2023-04-20"),
    "UoblbJEnto09npxpwkicdEdwnge": ("", "2023-07-18"),
    "FeizbAzqpovIwTx26x8cOtuunlh": ("", "2025-05-21"),
    "IES4bGZkHoJfNyxpgFVcd1Dmnoc": ("发车文图片合集.sketch", "2026-01-27"),

    # ── 常用图表（y5NBNV）───────────────────────────────────────────────
    "XIRjbEbtBoTPrXxhYrhcBUKvnWw": ("第418期直播 第7页", ""),
    "UFLVb2r9fovYrfxh5qIc7h5MnDd": ("", ""),
    "DI87btwJIoAhUsxut5ucxTy9nwh": ("第401期直播 第19页", ""),
    "RFTLbG1NrokQgFxBRJZcoAbPnHf": ("", ""),
    "YDe3boSWEoNvv6x7VGgcUU9Xn2b": ("", ""),
    "OAzfb4Ah9opVZ8xVOX9cpttlnof": ("", ""),
    "J7A3bwyG3ocfBjx7PbocevF9n3b": ("", ""),
    "UivNbktvoobT8pxY40AcbsXbnFh": ("", ""),
    "K06xb6xYnowg1Axwxx6czZoinbh": ("", ""),
    "FBBHbIsEEoGjn9xSLdecYVkPnPg": ("", ""),
    "Ywizbj9SJoDTPIxUfH1c8uf7nXc": ("", ""),
    "MkAmbJNFYo31BKxAT7Ic7ODXnbd": ("第398期直播 第3页", ""),
    "RGaCbTCwjoVi7Qx8aJcc3l1Qnxh": ("", ""),
    "P9ODbcqgKoGV2MxqnaCcy1XNn6f": ("", ""),
    "IA9xbM3HYosnq0xHWWWcv03enQe": ("第398期直播 第1页", ""),
    "RDnBbNSUEoNgAHxAOiRcx8DCn8f": ("", ""),
    "VXznbgYOKomXLlx4kn5cEGj9nAr": ("", ""),
    "WMSfbOoTUowulExsHX5cPq7znff": ("第431期直播 第15页", ""),
    "JdMHbGizBozcfYxFFTIc9RKfn5d": ("", ""),
    "UHWHbA0WaoNTWyxSjAwcZvZnnfe": ("2025年终投资总结", ""),
    "ILSzbFj3sozvZnx6XsBcA1dOnUh": ("第436期直播 第12页", ""),
    "ANLobNvbboGUHexYjyjc9LOynWh": ("第436期直播 第12页", ""),
    "VbR6b9nDHonbg0xJwNdcisognVd": ("第436期直播 第12页", ""),
    "DvozbWRYJoFUekxenPMcbmDBnZb": ("第404期直播 第13页", ""),
    "OL2fbwGDAo4Inqx6qXbcYNCpnOc": ("第404期直播 第5页", ""),
    "K7GTbUpXQoCBSUxPy9ycszUmnhc": ("第404期直播 第4页", ""),
    "FwVLbsF5uoCgspxoZNccrKH4nGd": ("", ""),
    "LgTZb8c0ho0JnfxgmFgcWSZRnVb": ("", ""),
    "YsmDbV6y7od4ApxcZvzcPQ3MnZe": ("", ""),
    "UoddbevP0oFqS3xu8xYcIbuDn5d": ("第365期直播 第22页", ""),
    "T21ubc5zBo6TqVxhSqUcQSCFn8d": ("", ""),
    "HWbcbep39oUPT4x6FMScOqTjngf": ("", ""),
    "QBGLbLxU2ocUiMxpv6hcJPlcnpg": ("", ""),
    "Qiodb052qoY8HGxFTuSctqH3nff": ("", ""),
    "LcEpb8KXZoTTN3xiSbccIQJTnFf": ("", ""),
    "PaUJbm8Wpoqg5LxywBMccc7Rnnf": ("", ""),
    "LfRjbJsc2om9CXxgsgHcoInlnXc": ("", ""),
    "GzOvbk0Xjo6eINx1KY2cpoF8n1g": ("", ""),
    "UdHCb0TrvowUiexPUwJcS0S4nC2": ("", ""),
    "Wv7bbOBZboptJexlRBtcZVZXnDc": ("", ""),
    "Mkw1bKUePoVKuVxl8SmcjOAZnQc": ("", ""),
    "MhkYbV2o5otEJNxygIDcH5VfnOb": ("", ""),
    "BFNzbvhupoUYJWxkdvfcl8Oen7c": ("第401期直播 第17页", ""),
    "LDHebSWY2oerawxrh8YcMwYDnNf": ("第405期直播 第12页", ""),
    "Rb4rbNW4ronh2gxIuWfc4XbBnff": ("第417期直播 第4页", ""),
    "BdGobOkdboVFXoxIMp9cONt5n0e": ("第420期直播 第11页", ""),
    "OZEfb7T7Gofb2zxzleTcMfdlnnh": ("", ""),
    "IncJbyrS8olGL9xpKf0cF5fBnTg": ("", ""),
    "LUbWbDjV7oOjBax7lYacedxpnUe": ("", ""),
    "Wa4Kb5CXSoUX2fxfKlKcWngrnbb": ("", ""),

    # ── 指数直播常用（2ck3Vo）──────────────────────────────────────────
    "GgwhbaByloBm5Dxij7GcN5qznmh": ("第432期直播 第8页", ""),
    "QiTSbYG0ToImKMxU55pc5G3unbc": ("第378期直播 第3页", ""),
    "FE9dblDNIos2OoxxaOdchGqPnsd": ("第361期直播 第3页", ""),
    "CzhVbCXyhovLNWxRvv6cTUZsnmd": ("第399期直播 第16页", ""),
    "SjYbbNpg4opoxwxwkyycNN6PnXd": ("第429期直播 第6页", ""),
    "M3fgbrpHSojPtDxvXCPceJ10nic": ("第399期直播 第22页", ""),
    "GuJgbEiKho5T32xyQPwcPQu4n7c": ("第428期直播 第7页", ""),
    "PBusbdTkWoC4CoxBWmHcCBMHn4d": ("第428期直播 第8页", ""),
    "ThMdbasWYowctxx51fbcUXKknkh": ("第404期直播 第6页", ""),
    "R5l4bbFnsooYT5x3exPcSPBdnL3": ("第383期直播 第12页", ""),
    "CqtobjOH2o9px9x5xBCcdLwenRc": ("第383期直播 第13页", ""),
    "IoODbD0dZoATLOxhagFc5y6snSd": ("第432期直播 第17页", ""),
    "X2jobGrfmomEwJxWV4XcKR1CnJc": ("第428期直播 第16页", ""),
    "UnztbalVvomR3GxNyduczaBLnfc": ("第396期直播 第21页", ""),
    "S1crbVATMo77zIxbrK2c5ynUn0g": ("第396期直播 第22页", ""),
    "C8NYbo2ZnocoBlxkazScaPwInHd": ("第425期直播 第7页", ""),
    "NE7Vb7KgDo4SBFx6AWwcYtJwn1c": ("2024年12月11日中信出版社PPT 第46页", ""),
    "DscRbBicHosx7yxbKVNcdDaEn2e": ("第377期直播 第17页", ""),
    "VOUjbXNfeozYadxLBDUcZm7bngh": ("第308期直播 第9页", ""),
    "AxczbQnXIofENOxfJXxcsGJvnFc": ("第376期直播 第16页", ""),
    "T2aXb9v7co1dzkxLjkkcojPBnfh": ("第385期直播 第4页", ""),
    "I0oGbvwetoNRBqxTiFOchtmpno9": ("第388期直播 第19页", ""),
    "X0Pcb4sMrozzsSxHVaHc2IJNnig": ("第428期直播 第9页", ""),
    "ATH1bbtOsodLIixQqTWcl55tn1g": ("第402期直播 第9页", ""),
    "VnaEbCOXeoShb6xOR0UcCCbLnJe": ("第430期直播 第6页", ""),
    "GXcxbvcXxoxEM1xbEsZcSwRonPf": ("第429期直播 第3页", ""),

    # ── 组合（Nl8lkL）────────────────────────────────────────────────────
    "TTR1bqEy2oTV25x5p4TcE6RSnBg": ("第427期直播 第4页", ""),
    "SxeAb2wY9o7ODnxsRI6c75RlnAb": ("", ""),
    "Imn9bSyfZoKUcOxqGkBcDCbcngh": ("第418期直播 第12页", ""),
    "ZH9Mb5su7owvByx58becrJCHnfh": ("", ""),
    "PLIEbHXSXoFjudxMSvocyMIGn5K": ("第364期直播 第14页", ""),
    "M2EYbEIyBomiJwxhaU3cJpGGnCh": ("第428期直播 第36页", ""),
    "LyKRbA2XWofUTjx4KUxcTMuWnXg": ("第428期直播 第37页", ""),
    "UVH5boLOVot3Tnx5PaucdANinbg": ("第403期直播 第18页", ""),
    "Z5p4bDwJcoHhNBxfeSicB3LcnYf": ("", ""),
    "LcZmbvMpMo77Bzx6izZcdoDWnNb": ("第428期直播 第17页", ""),
    "AYhobt8tpouMdzxw5shceMXqnoe": ("第428期直播 第18页", ""),
    "DoJCbWvE7oAE4GxY2WCcyHzBnyd": ("第403期直播 第13页", ""),
    "V4wZbXPRAotJpGxRNM8cABOsnRb": ("第403期直播 第13页", ""),
    "GrvCbbGHsocbNQxrAx1cJcCvnTc": ("第398期直播 第16页", ""),
    "IHvvbs1VsosFeaxUyNWcjzsaneb": ("第416期直播 第10页", ""),
    "PZTybEPRvoPfqHx78f8cUdlOnVg": ("第428期直播 第21页", ""),
    "TTH1bQFMso0yhoxcQR2cbwd8n4f": ("", ""),
    "GClVbDJ9Wo8BlMxOt69cEASHnqf": ("第398期直播 第17页", ""),
    "AFr1bWfpyohvvYxQJhlcOadXnQf": ("", ""),
    "NaOWbCiktoo0VdxZAshcoSWTnYd": ("第398期直播 第8页", ""),
    "FDPRbXGEgoqllVx9ZqEcY78ynVg": ("第398期直播 第20页", ""),
    "DgkibylZRoJQg0xlSTuc5NLRnSg": ("第419期直播 第15页", ""),
    "ENxhbpWj1oLJJuxEpCKczuZ3nhh": ("", ""),
    "JYPAbnd9Yo8cDBxDiuOcYshsndf": ("", ""),
    "GuzhbUkOmoES27xJuhScQHMUnVc": ("第408期直播 第8页", ""),
}

conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row

# 建立 filename_prefix → asset_id 的映射（通过 versions 表里的 filename）
rows = conn.execute('''
    SELECT a.id, a.name, v.filename
    FROM assets a JOIN versions v ON a.id = v.asset_id AND v.is_current = 1
''').fetchall()

# filename 格式是 {asset_id}_v1.png，从中提取 asset_id
asset_map = {row['id']: row for row in rows}

# 读出每个 version 的 filename，反推 asset_id（filename 以 asset_id 开头）
ver_rows = conn.execute('SELECT asset_id, filename FROM versions').fetchall()

# token 存在 filename 中吗？不，filename 是 uuid_vN.ext 格式
# 我们需要另一种方式关联：在批量导入时 token 没存进 DB
# 解决方案：在 versions 表加 source_token 列，或通过名称模糊匹配
# 这里用名称精确匹配来关联

# 构建 name → asset_id 映射（来自 batch_import.py 的 ASSETS 列表）
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 手动内联 ASSETS 的 token → name 映射（来自 batch_import.py）
TOKEN_NAME = {
    "XxXYbWqZgo1KTPxXjiQca5ocnbe": "6个钉系列投顾组合简介",
    "OPNcbTvHMo7AnwxrwMRcOQvNnUf": "投资者越跌越买",
    "XHBibv2MCoFpELxsq4ZcFuWinYg": "2022年中证全指走势与主动优选指数增强申购量",
    "Yke8bBpfto6Auwx87J4cnOR9n8T": "不同星级买入持有24个月收益和风险（2025年10月）",
    "B9fZbH738osQjcxo89PchXU4njh": "不同星级买入持有24个月收益和风险（2025年底）",
    "YCtZbc5xdoQzokxdwJzcz6qynmb": "不同股债比例下收益和风险",
    "IvrNbzNnYoAi7SxNh8ucE5qCnF0": "不同股债比例图（备用）",
    "OHxNbaJFxoao3cxtf5Jc3L3AnAb": "均衡风格主动基金超额收益（中欧新蓝筹周蔚文）",
    "F2dPblBbwovvwXx7G2mcYsHnnBf": "指数增强基金超额收益（建信中证500增强）",
    "EKeZbbvImoKVptxU2i8c5fFBnrd": "定投微笑曲线",
    "B9zLbuUOEozU2XxaQhZcir6Sn5d": "主动优选调仓前后风格持仓占比（2023年8月）",
    "CgZtbBeI3o3gDyx543Kcsoi1nuQ": "微笑曲线（全指医药中证全指）",
    "Nbo5bnesPoNssCx4BDAc76m7nuc": "风格轮动",
    "D10ObC2cWo6FIJxYtlOcDwEmnpf": "大小盘轮动",
    "GY2db7y1VoR61Yx7Ultc2tBwnif": "投顾费示意图1",
    "Mr2Ub5s84oDBfqxTGBPc4YYsnSc": "投顾费示意图2",
    "HA1MbyNPLoYV4TxIrs8cnEmCn0e": "投顾费示意图3",
    "Rfohb61DOozUcCxokxgcP04wnle": "利率和价格的关系（国债收益率）",
    "UoblbJEnto09npxpwkicdEdwnge": "利率和价格的关系（利息相关性）",
    "FeizbAzqpovIwTx26x8cOtuunlh": "危机清单",
    "IES4bGZkHoJfNyxpgFVcd1Dmnoc": "跟投步骤图",
    "XIRjbEbtBoTPrXxhYrhcBUKvnWw": "不同资产不同涨同跌",
    "UFLVb2r9fovYrfxh5qIc7h5MnDd": "银行螺丝钉头像",
    "DI87btwJIoAhUsxut5ucxTy9nwh": "钉大头像",
    "RFTLbG1NrokQgFxBRJZcoAbPnHf": "logo",
    "YDe3boSWEoNvv6x7VGgcUU9Xn2b": "不同股债比例下收益和风险（常用图表版）",
    "OAzfb4Ah9opVZ8xVOX9cpttlnof": "螺丝钉作品合集",
    "J7A3bwyG3ocfBjx7PbocevF9n3b": "阈值表2022年1月版本A",
    "UivNbktvoobT8pxY40AcbsXbnFh": "阈值表2022年1月版本B",
    "K06xb6xYnowg1Axwxx6czZoinbh": "不同星级买入持有24个月收益和风险（常用图表版）",
    "FBBHbIsEEoGjn9xSLdecYVkPnPg": "胜率-朱少醒富国天惠",
    "Ywizbj9SJoDTPIxUfH1c8uf7nXc": "钉大课堂小程序二维码",
    "MkAmbJNFYo31BKxAT7Ic7ODXnbd": "今天几星小程序查看星级指标",
    "RGaCbTCwjoVi7Qx8aJcc3l1Qnxh": "公众号二维码",
    "P9ODbcqgKoGV2MxqnaCcy1XNn6f": "ETF估值表小程序二维码",
    "IA9xbM3HYosnq0xHWWWcv03enQe": "螺丝钉星级指标",
    "RDnBbNSUEoNgAHxAOiRcx8DCn8f": "螺丝钉TITLE不含东方证券",
    "VXznbgYOKomXLlx4kn5cEGj9nAr": "今天几星小程序二维码",
    "WMSfbOoTUowulExsHX5cPq7znff": "微笑曲线（周期性是固有特征）",
    "JdMHbGizBozcfYxFFTIc9RKfn5d": "定投微笑曲线（常用图表版）",
    "UHWHbA0WaoNTWyxSjAwcZvZnnfe": "获奖长图（更新至2025年底）",
    "ILSzbFj3sozvZnx6XsBcA1dOnUh": "风格轮动图A",
    "ANLobNvbboGUHexYjyjc9LOynWh": "风格轮动图B",
    "VbR6b9nDHonbg0xJwNdcisognVd": "风格轮动图C",
    "DvozbWRYJoFUekxenPMcbmDBnZb": "成长价值风格表现差不多",
    "OL2fbwGDAo4Inqx6qXbcYNCpnOc": "成长风格代表品种",
    "K7GTbUpXQoCBSUxPy9ycszUmnhc": "价值风格代表品种",
    "FwVLbsF5uoCgspxoZNccrKH4nGd": "均衡风格主动基金超额收益和规模的关系",
    "LgTZb8c0ho0JnfxgmFgcWSZRnVb": "指数增强基金超额收益和规模的关系",
    "YsmDbV6y7od4ApxcZvzcPQ3MnZe": "投资风格与生命周期对应",
    "UoddbevP0oFqS3xu8xYcIbuDn5d": "分散配置策略指数（A500+中证红利）",
    "T21ubc5zBo6TqVxhSqUcQSCFn8d": "长期持有",
    "HWbcbep39oUPT4x6FMScOqTjngf": "危机清单（常用图表版）",
    "QBGLbLxU2ocUiMxpv6hcJPlcnpg": "课程小助手A",
    "Qiodb052qoY8HGxFTuSctqH3nff": "课程小助手B",
    "LcEpb8KXZoTTN3xiSbccIQJTnFf": "课程小助手C",
    "PaUJbm8Wpoqg5LxywBMccc7Rnnf": "课程地图",
    "LfRjbJsc2om9CXxgsgHcoInlnXc": "今天几星（主图）",
    "GzOvbk0Xjo6eINx1KY2cpoF8n1g": "今天几星-牛熊信号板",
    "UdHCb0TrvowUiexPUwJcS0S4nC2": "今天几星-组合日报",
    "Wv7bbOBZboptJexlRBtcZVZXnDc": "今天几星-钉大课堂",
    "Mkw1bKUePoVKuVxl8SmcjOAZnQc": "今天几星-螺丝钉估值表",
    "MhkYbV2o5otEJNxygIDcH5VfnOb": "螺丝钉星级",
    "BFNzbvhupoUYJWxkdvfcl8Oen7c": "四点几星级该怎么办",
    "LDHebSWY2oerawxrh8YcMwYDnNf": "历次市场底部点数在提升",
    "Rb4rbNW4ronh2gxIuWfc4XbBnff": "盈利长期上涨",
    "BdGobOkdboVFXoxIMp9cONt5n0e": "指数市场长期向上历次熊市点位提升",
    "OZEfb7T7Gofb2zxzleTcMfdlnnh": "净申购越跌越买A",
    "IncJbyrS8olGL9xpKf0cF5fBnTg": "净申购越跌越买B",
    "LUbWbDjV7oOjBax7lYacedxpnUe": "备用图A",
    "Wa4Kb5CXSoUX2fxfKlKcWngrnbb": "备用图B",
    "GgwhbaByloBm5Dxij7GcN5qznmh": "基本面强弱对指数涨幅的影响",
    "QiTSbYG0ToImKMxU55pc5G3unbc": "常见的四类指数",
    "FE9dblDNIos2OoxxaOdchGqPnsd": "常见策略指数",
    "CzhVbCXyhovLNWxRvv6cTUZsnmd": "调仓降低价值策略指数的估值",
    "SjYbbNpg4opoxwxwkyycNN6PnXd": "红利指数调仓低买高卖",
    "M3fgbrpHSojPtDxvXCPceJ10nic": "红利指数的金融行业占比",
    "GuJgbEiKho5T32xyQPwcPQu4n7c": "螺丝钉星级和指数估值表判断市场整体",
    "PBusbdTkWoC4CoxBWmHcCBMHn4d": "不同行情下的螺丝钉星级和指数估值表",
    "ThMdbasWYowctxx51fbcUXKknkh": "快速查询指数当前估值",
    "R5l4bbFnsooYT5x3exPcSPBdnL3": "快速查询指数历史估值",
    "CqtobjOH2o9px9x5xBCcdLwenRc": "螺丝钉指数地图快速查看各指数详情",
    "IoODbD0dZoATLOxhagFc5y6snSd": "股票估值表+今天几星快速查询指数估值",
    "X2jobGrfmomEwJxWV4XcKR1CnJc": "红利估值表",
    "UnztbalVvomR3GxNyduczaBLnfc": "港股估值表A",
    "S1crbVATMo77zIxbrK2c5ynUn0g": "港股估值表B",
    "C8NYbo2ZnocoBlxkazScaPwInHd": "各类估值表低估品种",
    "NE7Vb7KgDo4SBFx6AWwcYtJwn1c": "引导关注螺丝钉公众号三色估值表",
    "DscRbBicHosx7yxbKVNcdDaEn2e": "美股及全球指数估值表",
    "VOUjbXNfeozYadxLBDUcZm7bngh": "黄金牛熊信号板",
    "AxczbQnXIofENOxfJXxcsGJvnFc": "螺丝钉头像（指数直播版）",
    "T2aXb9v7co1dzkxLjkkcojPBnfh": "价值策略的起源",
    "I0oGbvwetoNRBqxTiFOchtmpno9": "红利指数一览表",
    "X0Pcb4sMrozzsSxHVaHc2IJNnig": "低估买入高估止盈案例",
    "ATH1bbtOsodLIixQqTWcl55tn1g": "低估买入正常估值持有的案例",
    "VnaEbCOXeoShb6xOR0UcCCbLnJe": "指数基金收益来源拆解",
    "GXcxbvcXxoxEM1xbEsZcSwRonPf": "指数基金收益来源（备用）",
    "TTR1bqEy2oTV25x5p4TcE6RSnBg": "不同星级下适合投资哪个组合",
    "SxeAb2wY9o7ODnxsRI6c75RlnAb": "螺丝钉组合估值表",
    "Imn9bSyfZoKUcOxqGkBcDCbcngh": "全球组合",
    "ZH9Mb5su7owvByx58becrJCHnfh": "聚合页",
    "PLIEbHXSXoFjudxMSvocyMIGn5K": "投顾组合查看购买方式聚合页",
    "M2EYbEIyBomiJwxhaU3cJpGGnCh": "月薪宝调仓再平衡",
    "LyKRbA2XWofUTjx4KUxcTMuWnXg": "365调仓再平衡",
    "UVH5boLOVot3Tnx5PaucdANinbg": "月薪宝组合",
    "Z5p4bDwJcoHhNBxfeSicB3LcnYf": "债券类组合表现（月薪宝365）",
    "LcZmbvMpMo77Bzx6izZcdoDWnNb": "月薪宝现金流",
    "AYhobt8tpouMdzxw5shceMXqnoe": "月薪宝购买方式",
    "DoJCbWvE7oAE4GxY2WCcyHzBnyd": "主动优选A",
    "V4wZbXPRAotJpGxRNM8cABOsnRb": "主动优选B",
    "GrvCbbGHsocbNQxrAx1cJcCvnTc": "主动优选分散配置不同风格不同行业",
    "IHvvbs1VsosFeaxUyNWcjzsaneb": "主动优选调仓再平衡自动止盈",
    "PZTybEPRvoPfqHx78f8cUdlOnVg": "主动优选调仓再平衡（新版）",
    "TTH1bQFMso0yhoxcQR2cbwd8n4f": "指数增强组合",
    "GClVbDJ9Wo8BlMxOt69cEASHnqf": "指数增强分散配置大中小盘不同行业",
    "AFr1bWfpyohvvYxQJhlcOadXnQf": "月薪宝（备用）",
    "NaOWbCiktoo0VdxZAshcoSWTnYd": "主动优选指数增强",
    "FDPRbXGEgoqllVx9ZqEcY78ynVg": "月薪宝365",
    "DgkibylZRoJQg0xlSTuc5NLRnSg": "月薪宝365成立以来表现",
    "ENxhbpWj1oLJJuxEpCKczuZ3nhh": "365组合",
    "JYPAbnd9Yo8cDBxDiuOcYshsndf": "90组合A",
    "GuzhbUkOmoES27xJuhScQHMUnVc": "90组合B",
}

# 用名称找 asset_id
name_to_id = {}
for row in conn.execute('SELECT id, name FROM assets').fetchall():
    name_to_id[row['name']] = row['id']

ok = 0
skip = 0
for token, (source, updated_at) in SOURCE_MAP.items():
    name = TOKEN_NAME.get(token)
    if not name:
        continue
    asset_id = name_to_id.get(name)
    if not asset_id:
        print(f'  ⚠️  找不到素材：{name}')
        skip += 1
        continue
    if source and updated_at:
        conn.execute('UPDATE assets SET source=?, updated_at=? WHERE id=?', (source, updated_at + ' 00:00:00', asset_id))
    elif source:
        conn.execute('UPDATE assets SET source=? WHERE id=?', (source, asset_id))
    elif updated_at:
        conn.execute('UPDATE assets SET updated_at=? WHERE id=?', (updated_at + ' 00:00:00', asset_id))
    ok += 1

conn.commit()
conn.close()
print(f'完成：更新 {ok} 条，跳过 {skip} 条')
