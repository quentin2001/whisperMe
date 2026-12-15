from concurrent.futures import ThreadPoolExecutor
import re
from app.config import config
from app.core import logger
from app.core.llm_utils import call_llm
from app.core.prompt_manager import BUILTIN_TEMPLATES, get_template_prompt, load_prompt

print = logger.info
_FILLER_PATTERN = re.compile(r"^[\s]*(嗯+|啊+|呃+|额+|哦+|唉+|哎+|诶+|对对对|是是是|好好好|对的对的|没错没错|就是就是|然后然后)[\s。，、！？.,!?]*$")
_FILLER_INLINE_PATTERN = re.compile(r"(?:^|(?<=[。，、！？.,!?\s]))(?:嗯+|啊+|呃+|额+|哦+|就是说|那个|然后嘛|对吧|你知道吗|怎么说呢)(?=[。，、！？.,!?\s]|$)")


class PodcastSummarizer:
    def _split_transcript_into_chunks(self, lines: list[str], max_chars: int, overlap_lines: int = 15) -> list[list[str]]:
        if not lines:
            return [[]]
        chunks, cur, cur_len = [], [], 0
        safe_max, safe_ov = max(1, int(max_chars)), max(0, int(overlap_lines))
        for line in lines:
            llen = len(line) + 1
            if cur_len + llen > safe_max and cur:
                chunks.append(cur)
                keep = min(safe_ov, len(cur) - 1) if safe_ov > 0 else 0
                cur = cur[-keep:] if keep > 0 else []
                cur_len = sum(len(l) + 1 for l in cur)
            cur.append(line)
            cur_len += llen
        if cur:
            chunks.append(cur)
        return chunks

    def _denoise_transcript_lines(self, lines: list[str]) -> list[str]:
        if not lines:
            return lines
        denoised = []
        for line in lines:
            pfx, txt = ("", line)
            if ": " in line and len(line.split(": ", 1)[0]) < 30:
                pfx, txt = line.split(": ", 1)
                pfx += ": "
            if _FILLER_PATTERN.match(txt.strip()):
                continue
            cleaned = re.sub(r"\s{2,}", " ", re.sub(r"[，、]{2,}", "，", _FILLER_INLINE_PATTERN.sub("", txt).strip())).strip("，、。！？,. ")
            if len(cleaned) >= 2:
                denoised.append(pfx + cleaned if pfx else cleaned)
        return denoised

    def summarize(self, metadata: dict, transcript_segments: list[dict], speaker_mappings: dict = None, summary_mode: str = None, custom_prompt: str = None) -> str:
        summary_mode = summary_mode or config.get("summary_mode", "local")
        raw_spks = {s for s in (seg.get("speaker") or "" for seg in transcript_segments) if s not in ("", "UNKNOWN_SPEAKER", "未知发言人")}
        multi_spk = len(raw_spks) > 1
        lines = []
        for seg in transcript_segments:
            txt = seg.get("text", "").strip()
            if not txt:
                continue
            if multi_spk:
                sp = seg.get("speaker") or "未知发言人"
                lines.append(f"{speaker_mappings.get(sp, sp) if speaker_mappings else sp}: {txt}")
            else:
                lines.append(txt)
        lines = self._denoise_transcript_lines(lines)

        comments_txt = "\n".join(f"{i+1}. {c['author']} (点赞 {c['likes']}): {c['content']}" for i, c in enumerate(metadata.get("comments", []))) or "暂无评论数据"
        if custom_prompt:
            user_prompt = custom_prompt
        else:
            pdict = load_prompt()
            user_prompt = get_template_prompt(pdict.get("default_template_id", "standard")) or pdict.get("prompt") or BUILTIN_TEMPLATES["standard"]["prompt"]

        if len({seg.get("speaker") for seg in transcript_segments if seg.get("speaker")}) <= 1:
            user_prompt = (
                "[🚨 极重要防错声明] 本期未区分发言人：严禁臆测具体人名/主持人/嘉宾；发言人章节请改为“议题核心视点交锋与多维视角分析”。\n\n"
                + user_prompt
            )

        meta_block = (
            f"# 事实源数据：\n## 1. 播客元数据：\n- 标题：{metadata.get('title', '未知标题')}\n- 节目：{metadata.get('podcast_name', '未知播客')}\n"
            f"- 互动：点赞 {metadata.get('like_count', 0)}，评论 {metadata.get('comment_count', 0)}\n- 简介：\n---\n{metadata.get('shownotes', '暂无简介')}\n---\n\n"
            f"## 2. 热门听众评论：\n---\n{comments_txt}\n---\n"
        )
        system_prompt = user_prompt.replace("{{PODCAST_DATA}}", "\n[请仔细阅读下一条消息中提供的转录文本，并根据本指令生成总结报告]\n")
        max_char_len = 80000

        try:
            if lines and sum(len(l) for l in lines) > max_char_len:
                chunks = self._split_transcript_into_chunks(lines, max_char_len - 5000, overlap_lines=15)
                total = len(chunks)

                def _run_chunk(args):
                    i, ch = args
                    body = f"{meta_block}\n\n## 3. 播客对话转录文本 - 第 {i+1}/{total} 段：\n---\n" + "\n".join(ch) + f"\n---\n\n请生成第 {i+1}/{total} 段局部总结报告，严格遵守防伪守则并提炼核心观点与金句。"
                    return call_llm(body, system_prompt=system_prompt, summary_mode=summary_mode, label="LLM局部总结", timeout=600.0, temperature=0.2)

                if summary_mode == "online" and total > 1:
                    with ThreadPoolExecutor(max_workers=min(4, total)) as pool:
                        parts = list(pool.map(_run_chunk, enumerate(chunks)))
                else:
                    parts = [_run_chunk((i, ch)) for i, ch in enumerate(chunks)]
                merged = "\n\n---\n\n".join(f"### 第 {i+1} 段总结\n\n{s}" for i, s in enumerate(parts))
                merge_prompt = f"请合并《{metadata.get('title', '未知标题')}》({metadata.get('podcast_name', '未知播客')}) 的多段总结为完整、无重复的最终报告：\n---\n{merged}\n---\n\n目标结构：\n{user_prompt.replace('{{PODCAST_DATA}}', '').strip()}"
                return call_llm(merge_prompt, summary_mode=summary_mode, label="LLM合并总结", timeout=600.0, temperature=0.2)
            return call_llm(f"{meta_block}\n\n## 3. 播客对话转录文本：\n---\n" + "\n".join(lines) + "\n---\n", system_prompt=system_prompt, summary_mode=summary_mode, label="LLM全局总结", timeout=600.0, temperature=0.2)
        except Exception as e:
            return f"⚠️ **大模型生成总结失败**\n- **报错详情**：`{e}`\n- **解决方案**：\n  1. 检查 API Key、Base URL、Model 配置。\n  2. 本地模型请确认显存充足。"
