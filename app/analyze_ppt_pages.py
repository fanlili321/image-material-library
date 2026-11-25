"""
批量分析 357-457 期直播PPT，统计使用频率>=3的页面标题
步骤：
1. 进每期文件夹，找 PDF token
2. 下载 PDF
3. 用 pdfplumber 提取每页第一行大字（标题）
4. 统计频率，输出 >= 3 的页面
"""
import subprocess, json, os, re, tempfile, time
from collections import defaultdict
import pdfplumber

LARK_ENV = {**os.environ, "LARK_CLI_NO_PROXY": "1"}
TMPDIR = tempfile.mkdtemp()

# ── 357-457 期文件夹 token ─────────────────────────────────────────────
EPISODES = [
    (357, "BU5xfINevlit3sdymQCc8JMGnCf", "第357期-指数调仓，对我们投资有啥影响呢？"),
    (358, "KBZofAJPjlPCJ1dDeAecAhXmnhd", "第358期-上证180指数规则修改，投资价值如何呢？"),
    (359, "OQRIfgoe2lv2fZdkmD0ctj4wnle", "第359期-红利系列指数投资指南"),
    (360, "ZvHifvMmdlXAfbdgAXecgNtGn1f", "第360期-个人养老基金：螺丝钉6步投资法"),
    (361, "YNGTfbZLYlWCOtdBKI4c2ME2nNh", "第361期-红利成长低波动指数，投资价值如何呢？"),
    (362, "TRSDf1J2MlE8j1dxstkcb0PknZd", "第362期-月薪宝投顾组合：获得定期现金流好选择"),
    (363, "D4hWfxxGilMktRdQ3CWcURt6nvh", "第363期-假期前买什么能获得收益，最晚何时买入？"),
    (364, "SFk4fnpgYlda16diM8icIOuGnPe", "第364期-年终奖投资指南"),
    (365, "Mjzhf887ll6IhQdGNQQchioHnkd", "第365期-个人养老金账户中的养老指数基金，该如何投资呢？"),
    (366, "UhSzfNUW5lOAiWdlr34ckrnmnrf", "第366期-365天投顾组合：牛市进可攻，熊市退可守"),
    (367, "OvTZf6O6SlUCCYdF8B5cgdXPnaf", "第367期-港股科技近期大涨，当前还能投资吗？"),
    (368, "HSNNfSoqKl7cm3dRWg8c25xqnoh", "第368期-红利指数近期低迷，该如何看待？"),
    (369, "DG0SfBM2JlbTcMd6zY9cI8DLnKg", "第369期-螺丝钉个人养老金定投实盘来啦"),
    (370, "F7qWfjHgVlHKtPd4MxbcusaTnof", "第370期-科创板、创业板相关指数，投资价值如何？"),
    (371, "M4PofesymlzRxWdIkC5cGvZ0nuc", "第371期-质量策略指数，投资价值如何？"),
    (372, "MtaZf9nbjlKQTidzJjYcyEy7nOf", "第372期-自由现金流指数，投资价值如何？"),
    (373, "XwiJfcevBlmyixdrRxncrhLvnbc", "第373期-中证A50指数，投资价值如何？"),
    (374, "UEXofQrRelXxVQdvdw0ceTRanqf", "第374期-必学：个税汇算清缴开始了，如何操作享优惠？"),
    (375, "Itjef5SLUl6LqwdPTEScXdvknvb", "第375期-优选300指数，投资价值如何？"),
    (376, "WAh2ff4Salq1Cfdc4FvcK8vtnDe", "第376期-全球股票市场大跌，我们该怎么办？"),
    (377, "KynJfK2lGl7u7GdyC5Jcmr3Wnpb", "第377期-全球股票市场大跌，美股出现低估了么？"),
    (378, "VsNjfdCzDlQdqhd03tycarR5nag", "第378期-港股指数基金投资指南"),
    (379, "HfatfHVvKlsBudd8Bo3cdrAznKh", "第379期-医药指数基金投资指南"),
    (380, "Qsj8fdw3klDZ2Fdpd3wcXjXTnAf", "第380期-黄金连续上涨，需要止盈么？"),
    (381, "TLpFf01yulWCesd33WQclULtnjh", "第381期-消费指数基金投资指南"),
    (382, "P2f0fNJ4ylYuUJdTM3Xc6hFfnPb", "第382期-财报更新，上市公司盈利增长情况如何？"),
    (383, "TuzIflgtalCSpqdFm6FcGuSrnFc", "第383期-红利指数，不同渠道估值数据不同，原因为何？"),
    (384, "PoLhffpMTlWxdZdk8fFcgUZfnld", "第384期-军工指数，投资价值如何？"),
    (385, "J4mgfIzJql3Ta7dLnTjc8IQMnye", "第385期-价值系列指数投资指南"),
    (386, "YZkLfeVhblKIAvd71egcdEiynsf", "第386期-红利指数上涨的底层逻辑是什么，还能持续吗？"),
    (387, "TgUrfBeG0lpNlads2xicD0kbnhd", "第387期-财报更新，港股上市公司盈利增长情况如何？"),
    (388, "Jowjf2NqflSKWCdoHIGcLKkAndg", "第388期-存款利率下降，会利好哪些品种？"),
    (389, "DhcrfkVzKl4qlvd4NRkc57kFnEc", "第389期-必学：个税汇算清缴即将截止，如何操作享优惠？"),
    (390, "I85XfhSnFl1PjIdIPU9czGBcnag", "第390期-指数调仓，对我们投资有啥影响呢？"),
    (391, "AjeQfXwP6lgFkidLtxOczZ9xn5d", "第391期-如何通过指数基金，投资全球股票市场？"),
    (392, "WkWnffIt4l1i0edawLncOSg5n3d", "第392期-银行指数上涨，该止盈了么？"),
    (393, "MFWuf5Nayl9rMmd4p0WcK8dUnPd", "第393期-中证价值指数，投资价值如何？"),
    (394, "SuBkfh0DTlbhXWd3waFcexnVnEc", "第394期-门槛降到30万，信托如何满足家庭财富需求"),
    (395, "ZZiKf59aclLSEUd02M9c7HuHngz", "第395期-月薪宝创新高，收益来源有哪些？需要调仓吗？"),
    (396, "OpsnfEzXmlEBa5dMDdec8Zwanab", "第396期-港股科技指数投资价值如何？四轮涨跌隐藏了哪些特点？"),
    (397, "Au0Gfpj3JlEDapdveeMcW4HOnef", "第397期-上涨了，该如何止盈？"),
    (398, "RXN3fNeLNlowi2dnRB6c6gwln1f", "第398期-从5星到3星，不同星级下，该如何投资呢？"),
    (399, "BvjwfUiPflkumjdXZKrcqxHKnRc", "第399期-中证全指自由现金流指数，投资价值如何？"),
    (400, "MoF0fJRbOlKrLSdpd4ccbYqanAf", "第400期-低迷的品种，何时迎来上涨，走出微笑曲线呢？"),
    (401, "NwQZf3va9lZz2zdOYgxcMKAPnde", "第401期-这轮牛市，跟历史上哪一轮比较像？"),
    (402, "FP9wfhxvElq10bdZIUxcSscOnJg", "第402期-上涨了，该如何止盈？"),
    (403, "CZWDfmlLhlPN27dQKaxcmnpKn2w", "第403期-4点几星级，有一笔钱该如何配置？"),
    (404, "Gmrffc1IBl3UPfdna2lcHtW6nBg", "第404期-A股结构性牛市，该如何应对？"),
    (405, "KNNcfOspmlXSYldTiweciwRfnBf", "第405期-A股港股的牛市有哪些特点，之后还会上涨吗？"),
    (406, "YBnofHhpLlMqZvdP7AJcavZ5nHh", "第406期-二季度财报更新，A股港股上市公司的盈利增长情况如何？"),
    (407, "BYdWfMOWqloX4GdSHYfcl3cvnce", "第407期-消费行业低迷，原因为何，未来还会起来吗？"),
    (408, "Wflgf5GYNlKMHXdfJEeceYCUnYf", "第408期-十分钟搞懂，债券基金该如何投资"),
    (409, "NtPKfqRNildfcAdDiZZcehxfn1R", "第409期-今年以来，哪些品种达到过高估？"),
    (410, "UhlOfYjkxlImQKdkg1PccsELnf0", "第410期-关税危机再起，对我们投资有什么影响？"),
    (411, "J258fKt4Nl8ecjdPjWBcIOB5nWg", "第411期-不同星级下，适合买什么品种？"),
    (412, "E6uzfHFaAljeUGdM3Avc9iF7nmh", "第412期-365天组合近期创新高，收益来源有哪些？适合投资吗？"),
    (413, "Dz9Qf5xJ6lPA8RdiOQBcEJX5noh", "第413期-短期波动后，A股港股还会继续向上吗？"),
    (414, "RGpSfNDOHl8ApNd5ELDcE935nxh", "第414期-美元降息，对我们投资有什么影响？"),
    (415, "RX7KfjfB1llwwwdzI07cEpqtndh", "第415期-黄金近期波动较大，还能上涨吗，当前估值如何？"),
    (416, "G05tfzCeAlUwbDdGpdbcKtfvnqb", "第416期-主动优选策略，近年来表现如何，该如何止盈？"),
    (417, "HhGdfo4Mfl0xuWd0Cg7cFrT6npb", "第417期-三季度财报更新，上市公司的盈利增长情况如何？"),
    (418, "DWW8fyigSlQX4BdGaMOcliSLnDg", "第418期-全球市场波动，我们该如何应对？"),
    (419, "Ijc3fVzSAltHdMdgCtFcniu0nMc", "第419期-「固收+」指数来啦：十分钟搞懂「股债恒定比例」指数"),
    (420, "Eh0TfGynLlPbMPdrhiQcp9h0n4c", "第420期-A股还是牛市吗？A股牛市有啥特征？"),
    (421, "ZnTSfjsNBlzo4wdWrjAcmArUn3f", "第421期-指数调仓，对我们投资有啥影响呢？"),
    (422, "MG7JfIhpilJ5ZSdpMc9cvzeSnwg", "第422期-月存千元，轻松养老：螺丝钉个人养老金定投实盘"),
    (423, "Xt4Tf9ncsl6P7ndau9gcohpEnXd", "第423期-红利品种，为何容易出现低估？"),
    (424, "VmsufjDr4lqIOfdfgP4cC0LxnFh", "第424期-新手投资指数基金，适合从哪些品种入门？"),
    (425, "Ffu4fgt4HlEGBodicDvcojrfnOg", "第425期-牛市中后期，有哪些信号要注意？"),
    (426, "WBFEfNzB9l7O7edQjGuchqcfnKg", "第426期-人民币升值，对投资有啥影响？"),
    (427, "IatPfx5iMlnEoUdn6j4cU3tNnie", "第427期-3点几星级，我们该如何投资？"),
    (428, "QdZOfjWCAlDJvJdPrpbcbTrrn8e", "第428期-上涨了，该如何止盈？"),
    (429, "RQ4CfpuwvlhzgAddLf4cGg9mnge", "第429期-红利低波动指数下跌，还能投资吗？"),
    (430, "RXZPfnRcJl7dyKdiLJrcqeeZnUc", "第430期-持有的品种，牛市里没到高估，该怎么办？"),
    (431, "QuJefsyFRlQJA3dyW9ccHneXnWf", "第431期-消费行业低迷，原因为何，未来估值还会起来吗？"),
    (432, "BPm4flQCWlDxoTdtearcycsMn3d", "第432期-A股港股医药表现不同，原因是啥？"),
    (433, "Rbihf3IqVlx6xkdst14c6LqznHd", "第433期-年终奖投资指南"),
    (434, "UQphfgASCldGbRdEcrdc4stAnHg", "第434期-压岁钱如何打理呢：取之于娃，用之于娃"),
    (435, "ELX3fuv9clw6hHdRfFkcmHqOntf", "第435期-港股科技类指数为啥波动，估值如何呢？"),
    (436, "GSTafW0KClHz25dtqUtcgAvOnDN", "第436期-如何搭配不同低估品种，做好基金组合？"),
    (437, "EwSff0e7klSNKCd6EBCcsNF4nuk", "第437期-月存千元，轻松养老：《个人养老金投资指南》新书上市啦"),
    (438, "Kg3FfdjGFlnnRUdrfpIcDg07nNf", "第438期-油价大幅上涨，对我们投资有什么影响？"),
    (439, "Bosgfw5nvlJhOpdRI9YcnPPunGc", "第439期-学会估值，轻松投资：如何使用估值指标"),
    (440, "WgWDfLPsblQUhldcGE9csuCVnGr", "第440期-指数估值百分位，该怎么使用？"),
    (441, "PS90fvWscle64RdfFA5cCLMFnLb", "第441期-全球市场波动，我们该如何抓住机会？"),
    (442, "W5Nufgxwyl6CZadWv0fcNLOlncc", "第442期-如何自制「固收+」指数基金？"),
    (443, "WZqbfLKHtlsjDBdWYLKclk5unFx", "第443期-红利低波指数，还能定投吗？"),
    (444, "KJOlfyLjclSDyidUUh2czbXVnMh", "第444期-学会估值，轻松投资：螺丝钉星级指标怎么用？"),
    (445, "VaJrfWcbulj3ytdPOjsc9t9wnbc", "第445期-必学：个税汇算清缴开始了，如何操作享优惠？"),
    (446, "N9XsfJtFUlymg1dDOFXcnJ3Rnlc", "第446期-财报更新，上市公司的盈利增长情况如何？"),
    (447, "U8dvfI7VBlHGLRdzi2YcGsVmnZc", "第447期-上涨了，股票基金组合该如何止盈？"),
    (448, "FVCTfc6yTlzQz5dqG3kcaorfnqh", "第448期-存款利率下行，哪些策略可以作为「存款+」？"),
    (449, "ZqYzfaPKWlXPo9dIqAfcBRixnTE", "第449期-这轮牛市跟历史比较，估值在什么位置？"),
    (450, "Zn69fc90LlawzKdmMmNcgxobnlg", "第450期-定投宽基指数，该如何做：螺丝钉指数增强组合定投复盘"),
    (451, "C1KDfYEfVleiOBdibUCcKVrXnoe", "第451期-牛市进入中后期了吗，我们该如何应对？"),
    (452, "MmaJfdeEQljng5dmDb7cvwCKnxg", "第452期-螺丝钉星级是什么，投资的时候如何用？"),
    (453, "SlnzfesE3lgf1zdqhrPcW5nlnvf", "第453期-复盘A股过去6轮牛熊市：牛熊市出现，是什么原因？"),
    (454, "Mck5f7Kd5lUZUQd1UlwcGw5inLg", "第454期-指数调仓，对我们投资有啥影响呢？"),
    (455, "ENsGf38MblajDvd5fwBcIdcJn9g", "第455期-黄金大幅波动，当前投资机会如何？"),
    (456, "QaOVf1G4olbEezd9NIpcp85vngh", "第456期-涨指数不涨个股，我们该怎么办？"),
    (457, "G0lVf76KslzU0ydQHvcchJp5n8c", "第457期-红利指数近期下跌，还能投资吗？"),
]

def lark_api(path, params):
    r = subprocess.run(
        ["lark-cli", "api", "GET", path, "--params", json.dumps(params)],
        capture_output=True, text=True, env=LARK_ENV
    )
    try:
        return json.loads(r.stdout)
    except:
        return {}

def get_pdf_token(folder_token):
    d = lark_api("/open-apis/drive/v1/files", {"folder_token": folder_token, "page_size": 20})
    for f in d.get("data", {}).get("files", []):
        if f.get("name", "").endswith(".pdf"):
            return f["token"], f["name"]
    return None, None

def download_pdf(file_token, filename):
    out = os.path.join(TMPDIR, filename)
    if os.path.exists(out) and os.path.getsize(out) > 1000:
        return out
    r = subprocess.run(
        ["lark-cli", "drive", "+download", "--file-token", file_token, "--output", filename],
        capture_output=True, text=True, cwd=TMPDIR, env=LARK_ENV
    )
    return out if os.path.exists(out) and os.path.getsize(out) > 1000 else None

def extract_slide_titles(pdf_path):
    """提取每页主标题：取字号最大或位置最靠上的文字块"""
    titles = {}
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for i, page in enumerate(pdf.pages, 1):
                words = page.extract_words(x_tolerance=3, y_tolerance=3, keep_blank_chars=False)
                if not words:
                    continue
                # 按 y 坐标排序，取最靠上区域（页面高度前30%）的文字
                page_h = page.height
                top_words = [w for w in words if w['top'] < page_h * 0.35]
                if not top_words:
                    top_words = words[:10]
                # 合并同行文字
                lines = defaultdict(list)
                for w in top_words:
                    line_key = round(w['top'] / 5) * 5
                    lines[line_key].append(w['text'])
                sorted_lines = [' '.join(v) for k, v in sorted(lines.items())]
                # 取第一行非空、非纯数字的文字作为标题
                title = ''
                for line in sorted_lines:
                    line = line.strip()
                    if line and not re.match(r'^\d+$', line) and len(line) > 1:
                        title = line
                        break
                if title:
                    titles[i] = title
    except Exception as e:
        pass
    return titles

# ── 主流程 ────────────────────────────────────────────────────────────
# title → [(episode_num, episode_name, page_num)]
title_occurrences = defaultdict(list)
# 也记录 标准化title → 原始title列表（用于合并相似标题）
episode_page_titles = {}  # (ep_num, page_num) → title

print(f"开始处理 {len(EPISODES)} 期，临时目录：{TMPDIR}\n")

for i, (ep_num, folder_token, ep_name) in enumerate(EPISODES, 1):
    print(f"[{i:3}/{len(EPISODES)}] {ep_name[:40]}", end=" ", flush=True)

    pdf_token, pdf_filename = get_pdf_token(folder_token)
    if not pdf_token:
        print("⚠️ 无PDF")
        continue

    pdf_path = download_pdf(pdf_token, pdf_filename)
    if not pdf_path:
        print("❌ 下载失败")
        continue

    titles = extract_slide_titles(pdf_path)
    print(f"✅ {len(titles)}页")

    for page_num, title in titles.items():
        # 标准化：去括号、去空格、统一引号
        norm = re.sub(r'[「」『』\[\]【】()（）\s]', '', title)
        norm = re.sub(r'[，,、。.!！?？：:]+$', '', norm)
        norm = norm[:30]  # 截断，避免细微差异
        title_occurrences[norm].append((ep_num, ep_name, page_num, title))
        episode_page_titles[(ep_num, page_num)] = title

    # 清理PDF节省空间
    try:
        os.remove(pdf_path)
    except:
        pass
    time.sleep(0.05)

# ── 统计高频页面 ─────────────────────────────────────────────────────
print("\n\n" + "="*60)
print(f"频率 >= 3 的页面标题（按频率排序）：")
print("="*60)

high_freq = [(norm, eps) for norm, eps in title_occurrences.items() if len(eps) >= 3]
high_freq.sort(key=lambda x: -len(x[1]))

results = []
for norm, eps in high_freq:
    display_title = eps[0][3]  # 用第一次出现的原始标题
    freq = len(eps)
    ep_list = ', '.join([f"第{e[0]}期" for e in eps])
    print(f"\n【{display_title}】  频率={freq}")
    print(f"  出现于：{ep_list}")
    for ep_num, ep_name, page_num, title in eps:
        print(f"    第{ep_num}期 第{page_num}页  {title}")
    results.append((display_title, freq, eps))

# 保存结果供后续导入
import pickle
result_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'freq_analysis.pkl')
with open(result_path, 'wb') as f:
    pickle.dump({'high_freq': high_freq, 'title_occurrences': title_occurrences}, f)
print(f"\n结果已保存到 freq_analysis.pkl，共 {len(high_freq)} 类高频页面")
