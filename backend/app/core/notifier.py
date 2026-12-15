import re
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from plyer import notification
from app.config import config

_NEXT_KWS = ['核心主旨', '目标受众', '含金量评级', '推荐等级', '核心观点', '议题提炼', '发言人', '听众口碑', '事实一致性', '1.', '2.', '3.', '4.', '5.']


class PodcastNotifier:
    def __init__(self):
        self.smtp_server = config.get("smtp_server", "smtp.qq.com")
        self.smtp_port = config.get("smtp_port", 465)
        self.smtp_username = config.get("smtp_username", "")
        self.smtp_password = config.get("smtp_password", "")
        self.smtp_sender = config.get("smtp_sender", "")
        self.recipient_email = config.get("notification_email", "")
        self.enable_win_notification = config.get("enable_win_notification", True)

    def send_desktop_notification(self, title: str, message: str):
        if not self.enable_win_notification:
            return
        try:
            notification.notify(title=title, message=message, app_name="whisperMe 本地播客处理中心", timeout=10)
        except Exception as e:
            print(f"⚠️ [LOG 异常] 无法发送 Windows 桌面通知: {e}")

    def send_email_notification(self, podcast_title: str, podcast_name: str, task_id: str, summary_md: str, like_count: int, comment_count: int, image_url: str = ""):
        if not self.smtp_username or not self.smtp_password or not self.recipient_email:
            print("⚠️ [LOG 警告] 未配置完整的 SMTP 邮件信息，跳过邮件提醒。")
            return False
        try:
            theme = convert_markdown_inline(extract_section(summary_md, ['核心主旨', '主旨'], _NEXT_KWS))
            audience = convert_markdown_inline(extract_section(summary_md, ['目标受众', '受众'], _NEXT_KWS))
            rating_desc = extract_section(summary_md, ['含金量评级与判定理由', '含金量评级', '评级'], _NEXT_KWS)
            recommend = convert_markdown_inline(extract_section(summary_md, ['推荐等级', '收听建议', '推荐'], _NEXT_KWS))

            m_score = re.search(r'评级为[：:\s]*\*{0,2}([A-D][\+\-]?)\*{0,2}', rating_desc) or re.search(r'[A-D][\+\-]?', rating_desc)
            score = m_score.group(1 if m_score.lastindex else 0).replace("*", "").strip() if m_score else "A"
            rating_desc_clean = convert_markdown_inline(re.sub(r'因此，?评级为.*$', '', rating_desc).strip())
            rating_color = "#ff9e64" if "B" in score else ("#73daca" if ("C" in score or "D" in score) else "#f7768e")
            host, guest = extract_speakers(summary_md, _NEXT_KWS)
            topics_html = format_markdown_to_html_cards(extract_section(summary_md, ['核心观点与议题提炼', '核心观点与议题', '核心观点', '议题提炼'], _NEXT_KWS))

            image_cell = (
                f'<td style="width:80px;padding-right:16px;vertical-align:middle;"><img src="{image_url}" alt="{podcast_title}" '
                f'style="width:80px;height:80px;border-radius:8px;object-fit:cover;border:1px solid rgba(255,255,255,0.2);"/></td>'
            ) if image_url else ""
            reason_html = f'<div style="font-size:12px;line-height:1.5;color:#a1a1aa;margin-top:10px;border-top:1px solid #262630;padding-top:8px;"><strong>评级理由：</strong>{rating_desc_clean}</div>' if rating_desc_clean else ""

            msg = MIMEMultipart("alternative")
            msg["Subject"] = f"🎙️ 播客总结卡片：【{podcast_title}】"
            msg["From"] = self.smtp_sender or self.smtp_username
            msg["To"] = self.recipient_email
            msg.attach(MIMEText(f"""<html><body style="font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;background:#0b0f19;color:#e2e8f0;padding:20px;margin:0;">
<div style="max-width:600px;margin:0 auto;background:#121218;border:1px solid #1f1f2e;border-radius:14px;overflow:hidden;box-shadow:0 12px 32px -4px rgba(0,0,0,0.7);">
<div style="background:linear-gradient(135deg,#7aa2f7,#9d7cd8);padding:24px;text-align:left;"><table style="width:100%;border-collapse:collapse;"><tr>{image_cell}<td style="vertical-align:middle;">
<div style="font-size:11px;font-weight:bold;color:rgba(255,255,255,0.85);text-transform:uppercase;letter-spacing:1.5px;margin-bottom:6px;">🎙️ {podcast_name} • AI 播客浓缩卡片</div>
<h2 style="color:#fff;margin:0 0 10px;font-size:20px;font-weight:bold;line-height:1.4;">{podcast_title}</h2>
<div style="font-size:13px;color:rgba(255,255,255,0.95);">主持：<span style="font-weight:bold;color:#73daca;">{host}</span> &nbsp;|&nbsp; 嘉宾：<span style="font-weight:bold;color:#ff9e64;">{guest}</span></div>
</td></tr></table></div>
<div style="padding:24px;">
<table style="width:100%;border-collapse:collapse;margin-bottom:24px;"><tr>
<td style="width:100px;text-align:center;vertical-align:middle;background:#181820;border:1px solid #262630;border-radius:10px 0 0 10px;padding:15px;"><div style="font-size:10px;color:#a1a1aa;margin-bottom:4px;">含金量评级</div><div style="font-size:36px;font-weight:900;color:{rating_color};line-height:1;">{score}</div></td>
<td style="background:#1a1a24;border:1px solid #262630;border-left:none;border-radius:0 10px 10px 0;padding:15px;vertical-align:top;"><div style="font-size:11px;color:#bb9af2;font-weight:bold;margin-bottom:5px;">🎯 核心收听建议</div><div style="font-size:13px;color:#e2e8f0;font-weight:bold;line-height:1.4;">{recommend}</div><div style="font-size:12px;color:#a1a1aa;margin-top:4px;line-height:1.4;"><strong>适合人群：</strong>{audience}</div></td>
</tr></table>
<div style="background:#181820;border:1px solid #262630;border-radius:10px;padding:18px;margin-bottom:24px;"><div style="font-size:13px;font-weight:bold;color:#7aa2f7;margin-bottom:8px;">📖 播客核心速览</div><div style="font-size:13px;line-height:1.6;color:#d4d4d8;">{theme}</div>{reason_html}</div>
<div style="margin-bottom:24px;"><div style="font-size:13px;font-weight:bold;color:#9d7cd8;margin-bottom:12px;">💡 核心议题与精选金句</div>{topics_html}</div>
<div style="background:#181820;border-radius:8px;padding:10px 15px;font-size:12px;color:#a1a1aa;margin-bottom:24px;text-align:center;">🔥 本集互动数据：👍 {like_count} 点赞 &nbsp;|&nbsp; 💬 {comment_count} 评论</div>
</div></div></body></html>""", "html"))

            if self.smtp_port == 465:
                server = smtplib.SMTP_SSL(self.smtp_server, self.smtp_port)
            else:
                server = smtplib.SMTP(self.smtp_server, self.smtp_port)
                server.starttls()
            server.login(self.smtp_username, self.smtp_password)
            server.sendmail(self.smtp_sender or self.smtp_username, self.recipient_email, msg.as_string())
            server.quit()
            return True
        except Exception as e:
            print(f"❌ [LOG 异常] 发送邮件失败: {e}")
            return False


def convert_markdown_inline(text: str) -> str:
    return re.sub(r'\*\*([^*]+)\*\*', r'<strong style="color: #ff9e64;">\1</strong>', text) if text else ""


def extract_section(text: str, keywords: list, next_keywords: list, default_val: str = "") -> str:
    next_pat = "|".join(next_keywords)
    for kw in keywords:
        m = re.search(rf'(?:^|\n)(?:[\s\d\.\-#\*]*(?:{re.escape(kw)})[ \t\*\:\：]*)([\s\S]*?)(?=\n(?:[\s\d\.\-#\*]*(?:{next_pat}))|$)', text)
        if m:
            return re.sub(r'^[:：\-\s]+', '', m.group(1).strip()).strip()
    return default_val


def format_markdown_body_to_html(body_text: str) -> str:
    if not body_text:
        return ""
    html_lines = []
    for line in body_text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        ml = "20px" if (len(line) - len(line.lstrip())) >= 2 else "10px"
        m_list = re.match(r'^[\-\*\+]\s+(.*)', stripped)
        content = m_list.group(1).strip() if m_list else stripped
        m_bold = re.match(r'^\*\*([^*]+)\*\*([：:\-\s]*)(.*)', content)
        if m_bold:
            val = re.sub(r'^[:：\-\s]+', '', m_bold.group(3).strip()).strip()
            inner, color = f'<strong style="color:#bb9af2;">{m_bold.group(1).strip()}：</strong>{convert_markdown_inline(val)}', ("#a1a1aa" if m_list else "#e2e8f0")
        else:
            inner, color = convert_markdown_inline(content), "#d4d4d8"
        margin, prefix = (f"8px 0 8px {ml}", "• ") if m_list else ("6px 0", "")
        html_lines.append(f'<div style="margin:{margin};line-height:1.5;color:{color};">{prefix}{inner}</div>')
    return "".join(html_lines)


def _clean_topic_hdr(s: str) -> str:
    return re.sub(r'^\*\*|\*\*[：:]*$', '', re.sub(r'^[\-\*\s]+', '', s).strip()).rstrip('：:*')


def format_markdown_to_html_cards(markdown_text: str) -> str:
    if not markdown_text:
        return ""
    html = markdown_text.strip().replace("<", "&lt;").replace(">", "&gt;")
    norm = [
        f"### {_clean_topic_hdr(line.strip())}"
        if not line.strip().startswith("###") and line.strip().startswith(("- **议题", "* **议题", "**议题")) and "**" in line.strip()
        else line
        for line in html.split("\n")
    ]
    parts = re.split(r'\n###\s+', "\n" + "\n".join(norm))
    cards = [f"<div style='color:#d4d4d8;font-size:13px;line-height:1.6;margin-bottom:20px;'>{format_markdown_body_to_html(parts[0].strip())}</div>"] if parts[0].strip() and not parts[0].strip().startswith("##") else []
    for part in parts[1:]:
        if not part.strip():
            continue
        lines = part.strip().split("\n")
        body_html = format_markdown_body_to_html("\n".join(lines[1:]).strip())
        cards.append(f'<div style="background:#1a1a24;border:1px solid #262630;border-radius:10px;padding:18px;margin-bottom:20px;border-left:4px solid #9d7cd8;"><h4 style="color:#7aa2f7;margin:0 0 12px;font-size:14px;border-bottom:1px solid rgba(255,255,255,0.05);padding-bottom:6px;">{convert_markdown_inline(lines[0].strip())}</h4><div style="color:#e2e8f0;font-size:13px;line-height:1.6;">{body_html}</div></div>')
    return "\n".join(cards)


def _extract_role(line_str: str, role_prefixes: tuple) -> str:
    bolds = re.findall(r'\*\*([^*]+)\*\*', line_str)
    if len(bolds) >= 2:
        return bolds[1].strip()
    if len(bolds) == 1 and not any(line_str.startswith(p) for p in role_prefixes):
        return bolds[0].strip()
    m = re.search(r'[：:]\s*(.*)', line_str)
    return m.group(1).strip() if m else ""


def extract_speakers(summary_md: str, next_kws: list):
    sec3 = extract_section(summary_md, ['发言人画像与立场分析', '角色定位', '发言人'], next_kws)
    host = guest = "未定位"
    for line in sec3.split('\n'):
        s = line.strip()
        if not s:
            continue
        if '主持人' in s or '主播' in s:
            host = _extract_role(s, ('**主持人', '**主播')) or host
        elif '嘉宾' in s:
            guest = _extract_role(s, ('**嘉宾',)) or guest
    clean = lambda x: re.sub(r'^[\-\*\s]+', '', re.sub(r'\s*[\(\uff08][sS][pP][eE][aA][kK][eE][rR]_\d+[\uff09\)]', '', x)).strip()
    return clean(host), clean(guest)


notifier = PodcastNotifier()
