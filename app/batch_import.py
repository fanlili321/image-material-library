"""
批量从飞书下载图片并导入素材库
"""
import subprocess
import os
import tempfile
import json
import requests
import time

API = "http://127.0.0.1:5000"
TMPDIR = tempfile.mkdtemp()

# 第一个表的 tokens（RagSsP5UfhRT7Kt5xJZcoQTXn9f）
_SHEET1_TOKENS = {
    "XxXYbWqZgo1KTPxXjiQca5ocnbe", "OPNcbTvHMo7AnwxrwMRcOQvNnUf", "XHBibv2MCoFpELxsq4ZcFuWinYg",
    "Yke8bBpfto6Auwx87J4cnOR9n8T", "B9fZbH738osQjcxo89PchXU4njh", "YCtZbc5xdoQzokxdwJzcz6qynmb",
    "IvrNbzNnYoAi7SxNh8ucE5qCnF0", "OHxNbaJFxoao3cxtf5Jc3L3AnAb", "F2dPblBbwovvwXx7G2mcYsHnnBf",
    "EKeZbbvImoKVptxU2i8c5fFBnrd", "B9zLbuUOEozU2XxaQhZcir6Sn5d", "CgZtbBeI3o3gDyx543Kcsoi1nuQ",
    "Nbo5bnesPoNssCx4BDAc76m7nuc", "D10ObC2cWo6FIJxYtlOcDwEmnpf", "GY2db7y1VoR61Yx7Ultc2tBwnif",
    "Mr2Ub5s84oDBfqxTGBPc4YYsnSc", "HA1MbyNPLoYV4TxIrs8cnEmCn0e", "Rfohb61DOozUcCxokxgcP04wnle",
    "UoblbJEnto09npxpwkicdEdwnge", "FeizbAzqpovIwTx26x8cOtuunlh", "IES4bGZkHoJfNyxpgFVcd1Dmnoc",
}
TOKEN_SPREADSHEET_MAP = {t: "RagSsP5UfhRT7Kt5xJZcoQTXn9f" for t in _SHEET1_TOKENS}

# ── 所有素材：(名称, fileToken, [标签列表]) ──────────────────────────────
ASSETS = [
    # ── 图片素材（第一个表 RagSsP5UfhRT7Kt5xJZcoQTXn9f）─────────────────
    ("6个钉系列投顾组合简介",             "XxXYbWqZgo1KTPxXjiQca5ocnbe", ["图片素材", "组合简介"]),
    ("投资者越跌越买",                    "OPNcbTvHMo7AnwxrwMRcOQvNnUf", ["图片素材", "逆势投资"]),
    ("2022年中证全指走势与主动优选指数增强申购量", "XHBibv2MCoFpELxsq4ZcFuWinYg", ["图片素材", "走势图"]),
    ("不同星级买入持有24个月收益和风险（2025年10月）", "Yke8bBpfto6Auwx87J4cnOR9n8T", ["图片素材", "星级", "收益风险"]),
    ("不同星级买入持有24个月收益和风险（2025年底）",  "B9fZbH738osQjcxo89PchXU4njh", ["图片素材", "星级", "收益风险"]),
    ("不同股债比例下收益和风险",           "YCtZbc5xdoQzokxdwJzcz6qynmb", ["图片素材", "股债比例"]),
    ("不同股债比例图（备用）",             "IvrNbzNnYoAi7SxNh8ucE5qCnF0", ["图片素材", "股债比例"]),
    ("均衡风格主动基金超额收益（中欧新蓝筹周蔚文）", "OHxNbaJFxoao3cxtf5Jc3L3AnAb", ["图片素材", "主动基金", "超额收益"]),
    ("指数增强基金超额收益（建信中证500增强）",     "F2dPblBbwovvwXx7G2mcYsHnnBf", ["图片素材", "指数增强", "超额收益"]),
    ("定投微笑曲线",                      "EKeZbbvImoKVptxU2i8c5fFBnrd", ["图片素材", "定投", "微笑曲线"]),
    ("主动优选调仓前后风格持仓占比（2023年8月）",   "B9zLbuUOEozU2XxaQhZcir6Sn5d", ["图片素材", "组合调仓", "风格占比"]),
    ("微笑曲线（全指医药中证全指）",        "CgZtbBeI3o3gDyx543Kcsoi1nuQ", ["图片素材", "微笑曲线"]),
    ("风格轮动",                          "Nbo5bnesPoNssCx4BDAc76m7nuc", ["图片素材", "风格轮动"]),
    ("大小盘轮动",                        "D10ObC2cWo6FIJxYtlOcDwEmnpf", ["图片素材", "大小盘", "风格轮动"]),
    ("投顾费示意图1",                     "GY2db7y1VoR61Yx7Ultc2tBwnif", ["图片素材", "投顾费"]),
    ("投顾费示意图2",                     "Mr2Ub5s84oDBfqxTGBPc4YYsnSc", ["图片素材", "投顾费"]),
    ("投顾费示意图3",                     "HA1MbyNPLoYV4TxIrs8cnEmCn0e", ["图片素材", "投顾费"]),
    ("利率和价格的关系（国债收益率）",      "Rfohb61DOozUcCxokxgcP04wnle", ["图片素材", "利率", "国债收益率"]),
    ("利率和价格的关系（利息相关性）",      "UoblbJEnto09npxpwkicdEdwnge", ["图片素材", "利率", "相关性"]),
    ("危机清单",                          "FeizbAzqpovIwTx26x8cOtuunlh", ["图片素材", "危机清单"]),
    ("跟投步骤图",                        "IES4bGZkHoJfNyxpgFVcd1Dmnoc", ["图片素材", "跟投", "定投"]),

    # ── 常用图表（y5NBNV）───────────────────────────────────────────────
    ("不同资产不同涨同跌",                 "XIRjbEbtBoTPrXxhYrhcBUKvnWw", ["常用图表"]),
    ("银行螺丝钉头像",                    "UFLVb2r9fovYrfxh5qIc7h5MnDd", ["常用图表", "头像", "常用图标"]),
    ("钉大头像",                          "DI87btwJIoAhUsxut5ucxTy9nwh", ["常用图表", "头像", "常用图标"]),
    ("logo",                             "RFTLbG1NrokQgFxBRJZcoAbPnHf", ["常用图表", "logo", "常用图标"]),
    ("不同股债比例下收益和风险（常用图表版）","YDe3boSWEoNvv6x7VGgcUU9Xn2b", ["常用图表", "股债比例"]),
    ("螺丝钉作品合集",                    "OAzfb4Ah9opVZ8xVOX9cpttlnof", ["常用图表", "作品合集"]),
    ("阈值表2022年1月版本A",              "J7A3bwyG3ocfBjx7PbocevF9n3b", ["常用图表", "阈值表"]),
    ("阈值表2022年1月版本B",              "UivNbktvoobT8pxY40AcbsXbnFh", ["常用图表", "阈值表"]),
    ("不同星级买入持有24个月收益和风险（常用图表版）","K06xb6xYnowg1Axwxx6czZoinbh", ["常用图表", "星级", "收益风险"]),
    ("胜率-朱少醒富国天惠",               "FBBHbIsEEoGjn9xSLdecYVkPnPg", ["常用图表", "胜率", "主动基金"]),
    ("钉大课堂小程序二维码",              "Ywizbj9SJoDTPIxUfH1c8uf7nXc", ["常用图表", "二维码", "常用图标"]),
    ("今天几星小程序查看星级指标",         "MkAmbJNFYo31BKxAT7Ic7ODXnbd", ["常用图表", "今天几星", "星级"]),
    ("公众号二维码",                      "RGaCbTCwjoVi7Qx8aJcc3l1Qnxh", ["常用图表", "二维码", "常用图标"]),
    ("ETF估值表小程序二维码",             "P9ODbcqgKoGV2MxqnaCcy1XNn6f", ["常用图表", "二维码", "常用图标", "估值表"]),
    ("螺丝钉星级指标",                    "IA9xbM3HYosnq0xHWWWcv03enQe", ["常用图表", "星级"]),
    ("螺丝钉TITLE不含东方证券",           "RDnBbNSUEoNgAHxAOiRcx8DCn8f", ["常用图表", "title", "常用图标"]),
    ("今天几星小程序二维码",              "VXznbgYOKomXLlx4kn5cEGj9nAr", ["常用图表", "二维码", "今天几星", "常用图标"]),
    ("微笑曲线（周期性是固有特征）",       "WMSfbOoTUowulExsHX5cPq7znff", ["常用图表", "微笑曲线"]),
    ("定投微笑曲线（常用图表版）",         "JdMHbGizBozcfYxFFTIc9RKfn5d", ["常用图表", "定投", "微笑曲线"]),
    ("获奖长图（更新至2025年底）",         "UHWHbA0WaoNTWyxSjAwcZvZnnfe", ["常用图表", "获奖", "长图"]),
    ("风格轮动图A",                       "ILSzbFj3sozvZnx6XsBcA1dOnUh", ["常用图表", "风格轮动"]),
    ("风格轮动图B",                       "ANLobNvbboGUHexYjyjc9LOynWh", ["常用图表", "风格轮动"]),
    ("风格轮动图C",                       "VbR6b9nDHonbg0xJwNdcisognVd", ["常用图表", "风格轮动"]),
    ("成长价值风格表现差不多",             "DvozbWRYJoFUekxenPMcbmDBnZb", ["常用图表", "风格", "成长价值"]),
    ("成长风格代表品种",                  "OL2fbwGDAo4Inqx6qXbcYNCpnOc", ["常用图表", "风格", "成长"]),
    ("价值风格代表品种",                  "K7GTbUpXQoCBSUxPy9ycszUmnhc", ["常用图表", "风格", "价值"]),
    ("均衡风格主动基金超额收益和规模的关系","FwVLbsF5uoCgspxoZNccrKH4nGd", ["常用图表", "主动基金", "超额收益"]),
    ("指数增强基金超额收益和规模的关系",   "LgTZb8c0ho0JnfxgmFgcWSZRnVb", ["常用图表", "指数增强", "超额收益"]),
    ("投资风格与生命周期对应",             "YsmDbV6y7od4ApxcZvzcPQ3MnZe", ["常用图表", "风格", "生命周期"]),
    ("分散配置策略指数（A500+中证红利）",  "UoddbevP0oFqS3xu8xYcIbuDn5d", ["常用图表", "策略指数", "红利"]),
    ("长期持有",                          "T21ubc5zBo6TqVxhSqUcQSCFn8d", ["常用图表", "长期持有"]),
    ("危机清单（常用图表版）",             "HWbcbep39oUPT4x6FMScOqTjngf", ["常用图表", "危机清单"]),
    ("课程小助手A",                       "QBGLbLxU2ocUiMxpv6hcJPlcnpg", ["常用图表", "课程", "小助手"]),
    ("课程小助手B",                       "Qiodb052qoY8HGxFTuSctqH3nff", ["常用图表", "课程", "小助手"]),
    ("课程小助手C",                       "LcEpb8KXZoTTN3xiSbccIQJTnFf", ["常用图表", "课程", "小助手"]),
    ("课程地图",                          "PaUJbm8Wpoqg5LxywBMccc7Rnnf", ["常用图表", "课程"]),
    ("今天几星（主图）",                   "LfRjbJsc2om9CXxgsgHcoInlnXc", ["常用图表", "今天几星"]),
    ("今天几星-牛熊信号板",               "GzOvbk0Xjo6eINx1KY2cpoF8n1g", ["常用图表", "今天几星", "牛熊信号"]),
    ("今天几星-组合日报",                  "UdHCb0TrvowUiexPUwJcS0S4nC2", ["常用图表", "今天几星", "组合日报"]),
    ("今天几星-钉大课堂",                  "Wv7bbOBZboptJexlRBtcZVZXnDc", ["常用图表", "今天几星", "课程"]),
    ("今天几星-螺丝钉估值表",              "Mkw1bKUePoVKuVxl8SmcjOAZnQc", ["常用图表", "今天几星", "估值表"]),
    ("螺丝钉星级",                        "MhkYbV2o5otEJNxygIDcH5VfnOb", ["常用图表", "星级"]),
    ("四点几星级该怎么办",                "BFNzbvhupoUYJWxkdvfcl8Oen7c", ["常用图表", "星级"]),
    ("历次市场底部点数在提升",             "LDHebSWY2oerawxrh8YcMwYDnNf", ["常用图表", "市场底部"]),
    ("盈利长期上涨",                      "Rb4rbNW4ronh2gxIuWfc4XbBnff", ["常用图表", "长期", "盈利"]),
    ("指数市场长期向上历次熊市点位提升",   "BdGobOkdboVFXoxIMp9cONt5n0e", ["常用图表", "长期", "熊市"]),
    ("净申购越跌越买A",                   "OZEfb7T7Gofb2zxzleTcMfdlnnh", ["常用图表", "净申购", "逆势投资"]),
    ("净申购越跌越买B",                   "IncJbyrS8olGL9xpKf0cF5fBnTg", ["常用图表", "净申购", "逆势投资"]),
    ("备用图A",                           "LUbWbDjV7oOjBax7lYacedxpnUe", ["常用图表"]),
    ("备用图B",                           "Wa4Kb5CXSoUX2fxfKlKcWngrnbb", ["常用图表"]),

    # ── 指数直播常用（2ck3Vo）──────────────────────────────────────────
    ("基本面强弱对指数涨幅的影响",         "GgwhbaByloBm5Dxij7GcN5qznmh", ["指数直播常用", "基本面"]),
    ("常见的四类指数",                     "QiTSbYG0ToImKMxU55pc5G3unbc", ["指数直播常用", "指数分类"]),
    ("常见策略指数",                       "FE9dblDNIos2OoxxaOdchGqPnsd", ["指数直播常用", "策略指数"]),
    ("调仓降低价值策略指数的估值",          "CzhVbCXyhovLNWxRvv6cTUZsnmd", ["指数直播常用", "调仓", "策略指数"]),
    ("红利指数调仓低买高卖",               "SjYbbNpg4opoxwxwkyycNN6PnXd", ["指数直播常用", "红利", "调仓"]),
    ("红利指数的金融行业占比",             "M3fgbrpHSojPtDxvXCPceJ10nic", ["指数直播常用", "红利", "行业占比"]),
    ("螺丝钉星级和指数估值表判断市场整体",  "GuJgbEiKho5T32xyQPwcPQu4n7c", ["指数直播常用", "星级", "估值表"]),
    ("不同行情下的螺丝钉星级和指数估值表",  "PBusbdTkWoC4CoxBWmHcCBMHn4d", ["指数直播常用", "星级", "估值表"]),
    ("快速查询指数当前估值",               "ThMdbasWYowctxx51fbcUXKknkh", ["指数直播常用", "估值表", "查询"]),
    ("快速查询指数历史估值",               "R5l4bbFnsooYT5x3exPcSPBdnL3", ["指数直播常用", "估值表", "查询"]),
    ("螺丝钉指数地图快速查看各指数详情",   "CqtobjOH2o9px9x5xBCcdLwenRc", ["指数直播常用", "指数地图"]),
    ("股票估值表+今天几星快速查询指数估值", "IoODbD0dZoATLOxhagFc5y6snSd", ["指数直播常用", "估值表", "今天几星"]),
    ("红利估值表",                        "X2jobGrfmomEwJxWV4XcKR1CnJc", ["指数直播常用", "红利", "估值表"]),
    ("港股估值表A",                       "UnztbalVvomR3GxNyduczaBLnfc", ["指数直播常用", "港股", "估值表"]),
    ("港股估值表B",                       "S1crbVATMo77zIxbrK2c5ynUn0g", ["指数直播常用", "港股", "估值表"]),
    ("各类估值表低估品种",                 "C8NYbo2ZnocoBlxkazScaPwInHd", ["指数直播常用", "估值表", "低估"]),
    ("引导关注螺丝钉公众号三色估值表",     "NE7Vb7KgDo4SBFx6AWwcYtJwn1c", ["指数直播常用", "估值表", "引导关注"]),
    ("美股及全球指数估值表",               "DscRbBicHosx7yxbKVNcdDaEn2e", ["指数直播常用", "美股", "全球", "估值表"]),
    ("黄金牛熊信号板",                    "VOUjbXNfeozYadxLBDUcZm7bngh", ["指数直播常用", "黄金", "牛熊信号"]),
    ("螺丝钉头像（指数直播版）",           "AxczbQnXIofENOxfJXxcsGJvnFc", ["指数直播常用", "头像", "常用图标"]),
    ("价值策略的起源",                    "T2aXb9v7co1dzkxLjkkcojPBnfh", ["指数直播常用", "价值策略"]),
    ("红利指数一览表",                    "I0oGbvwetoNRBqxTiFOchtmpno9", ["指数直播常用", "红利"]),
    ("低估买入高估止盈案例",              "X0Pcb4sMrozzsSxHVaHc2IJNnig", ["指数直播常用", "低估", "止盈"]),
    ("低估买入正常估值持有的案例",         "ATH1bbtOsodLIixQqTWcl55tn1g", ["指数直播常用", "低估", "持有"]),
    ("指数基金收益来源拆解",               "VnaEbCOXeoShb6xOR0UcCCbLnJe", ["指数直播常用", "收益来源"]),
    ("指数基金收益来源（备用）",            "GXcxbvcXxoxEM1xbEsZcSwRonPf", ["指数直播常用", "收益来源"]),

    # ── 组合（Nl8lkL）────────────────────────────────────────────────────
    ("不同星级下适合投资哪个组合",          "TTR1bqEy2oTV25x5p4TcE6RSnBg", ["组合", "星级"]),
    ("螺丝钉组合估值表",                   "SxeAb2wY9o7ODnxsRI6c75RlnAb", ["组合", "估值表"]),
    ("全球组合",                          "Imn9bSyfZoKUcOxqGkBcDCbcngh", ["组合", "全球"]),
    ("聚合页",                            "ZH9Mb5su7owvByx58becrJCHnfh", ["组合", "聚合页"]),
    ("投顾组合查看购买方式聚合页",          "PLIEbHXSXoFjudxMSvocyMIGn5K", ["组合", "购买方式", "聚合页"]),
    ("月薪宝调仓再平衡",                   "M2EYbEIyBomiJwxhaU3cJpGGnCh", ["组合", "月薪宝", "调仓再平衡"]),
    ("365调仓再平衡",                      "LyKRbA2XWofUTjx4KUxcTMuWnXg", ["组合", "365", "调仓再平衡"]),
    ("月薪宝组合",                        "UVH5boLOVot3Tnx5PaucdANinbg", ["组合", "月薪宝"]),
    ("债券类组合表现（月薪宝365）",         "Z5p4bDwJcoHhNBxfeSicB3LcnYf", ["组合", "月薪宝", "365", "债券"]),
    ("月薪宝现金流",                       "LcZmbvMpMo77Bzx6izZcdoDWnNb", ["组合", "月薪宝", "现金流"]),
    ("月薪宝购买方式",                    "AYhobt8tpouMdzxw5shceMXqnoe", ["组合", "月薪宝", "购买方式"]),
    ("主动优选A",                         "DoJCbWvE7oAE4GxY2WCcyHzBnyd", ["组合", "主动优选"]),
    ("主动优选B",                         "V4wZbXPRAotJpGxRNM8cABOsnRb", ["组合", "主动优选"]),
    ("主动优选分散配置不同风格不同行业",    "GrvCbbGHsocbNQxrAx1cJcCvnTc", ["组合", "主动优选", "分散配置"]),
    ("主动优选调仓再平衡自动止盈",          "IHvvbs1VsosFeaxUyNWcjzsaneb", ["组合", "主动优选", "调仓再平衡"]),
    ("主动优选调仓再平衡（新版）",          "PZTybEPRvoPfqHx78f8cUdlOnVg", ["组合", "主动优选", "调仓再平衡"]),
    ("指数增强组合",                       "TTH1bQFMso0yhoxcQR2cbwd8n4f", ["组合", "指数增强"]),
    ("指数增强分散配置大中小盘不同行业",    "GClVbDJ9Wo8BlMxOt69cEASHnqf", ["组合", "指数增强", "分散配置"]),
    ("月薪宝（备用）",                    "AFr1bWfpyohvvYxQJhlcOadXnQf", ["组合", "月薪宝"]),
    ("主动优选指数增强",                   "NaOWbCiktoo0VdxZAshcoSWTnYd", ["组合", "主动优选", "指数增强"]),
    ("月薪宝365",                         "FDPRbXGEgoqllVx9ZqEcY78ynVg", ["组合", "月薪宝", "365"]),
    ("月薪宝365成立以来表现",              "DgkibylZRoJQg0xlSTuc5NLRnSg", ["组合", "月薪宝", "365"]),
    ("365组合",                           "ENxhbpWj1oLJJuxEpCKczuZ3nhh", ["组合", "365"]),
    ("90组合A",                           "JYPAbnd9Yo8cDBxDiuOcYshsndf", ["组合", "90"]),
    ("90组合B",                           "GuzhbUkOmoES27xJuhScQHMUnVc", ["组合", "90"]),
]

# 去重（同一 token 只下载一次，但允许多个名称引用）
seen_tokens = {}

def token_to_spreadsheet(token):
    """根据 token 推断它属于哪个表格（用于 mount_node_token）"""
    # sheet_image token 需要配合来源表格的 spreadsheet token 才能下载
    # 第一个表：RagSsP5UfhRT7Kt5xJZcoQTXn9f
    # 第二个表：shtcnFkJSaAsjpVE9N2y7TNcmNg
    # 预先建映射
    return TOKEN_SPREADSHEET_MAP.get(token, "shtcnFkJSaAsjpVE9N2y7TNcmNg")


def download_image(token):
    if token in seen_tokens:
        return seen_tokens[token]
    filename = token
    spreadsheet = token_to_spreadsheet(token)
    result = subprocess.run(
        ["lark-cli", "api", "GET",
         f"/drive/v1/medias/{token}/download",
         "--params", json.dumps({"mount_node_token": spreadsheet, "mount_point": "sheet_image"}),
         "-o", filename],
        capture_output=True, text=True, cwd=TMPDIR
    )
    out = os.path.join(TMPDIR, filename)
    if result.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) < 100:
        # 尝试第二个表
        other = "RagSsP5UfhRT7Kt5xJZcoQTXn9f" if spreadsheet != "RagSsP5UfhRT7Kt5xJZcoQTXn9f" else "shtcnFkJSaAsjpVE9N2y7TNcmNg"
        result = subprocess.run(
            ["lark-cli", "api", "GET",
             f"/drive/v1/medias/{token}/download",
             "--params", json.dumps({"mount_node_token": other, "mount_point": "sheet_image"}),
             "-o", filename],
            capture_output=True, text=True, cwd=TMPDIR
        )
        if result.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) < 100:
            seen_tokens[token] = None
            return None
    # 解析 content_type 确定扩展名
    try:
        resp = json.loads(result.stdout)
        ct = resp.get("content_type", "")
    except Exception:
        ct = ""
    if "png" in ct:
        ext = ".png"
    elif "jpeg" in ct or "jpg" in ct:
        ext = ".jpg"
    elif "webp" in ct:
        ext = ".webp"
    elif "gif" in ct:
        ext = ".gif"
    else:
        # 文件头判断
        with open(out, 'rb') as f:
            header = f.read(12)
        if header[:4] == b'\x89PNG':
            ext = ".png"
        elif header[:2] == b'\xff\xd8':
            ext = ".jpg"
        else:
            ext = ".png"
    final = out + ext
    if os.path.exists(out):
        os.rename(out, final)
    seen_tokens[token] = final
    return final


def upload_to_library(filepath, name, tags):
    ext = os.path.splitext(filepath)[1].lower()
    mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
            "webp": "image/webp", "gif": "image/gif", "svg": "image/svg+xml"}.get(ext.lstrip('.'), "image/png")
    with open(filepath, 'rb') as f:
        resp = requests.post(f"{API}/api/assets", data={
            "name": name,
            "tags": ", ".join(tags),
        }, files={"file": (os.path.basename(filepath), f, mime)})
    return resp.status_code == 201


ok, fail, skip = 0, 0, 0
total = len(ASSETS)

print(f"共 {total} 条记录，开始处理...\n")

for i, (name, token, tags) in enumerate(ASSETS, 1):
    print(f"[{i:3}/{total}] {name[:30]:<30} token={token[:16]}...", end=" ", flush=True)
    filepath = download_image(token)
    if not filepath:
        print("❌ 下载失败")
        fail += 1
        continue
    if upload_to_library(filepath, name, tags):
        print("✅")
        ok += 1
    else:
        print("⚠️  上传失败")
        fail += 1
    time.sleep(0.1)

print(f"\n完成！成功 {ok} / 失败 {fail} / 共 {total}")
