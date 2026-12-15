import json
import re
from app.core import logger
from app.core.llm_utils import LLMError, call_llm
from app.database import db

print = logger.info
_INTERJECTIONS = set("嗯对啊哦吧呢呀啦哈哼嗨呗嘛呃喔呦哎好的噢唏嚯啥么是吗了嘿哟嗷呐哇")
_TEMPLATE_KWS = ("加入我们", "加入听友群", "关注我们", "日常指南", "播客合作", "联系我们", "小红书", "公众号", "微博", "商业合作", "制作人", "主播:", "主持:", "嘉宾:", "Staff", "团队:")


def get_dynamic_threshold(sample_count: int) -> float:
    if sample_count >= 10:
        return 0.75
    if sample_count >= 5:
        return 0.78
    return 0.80 if sample_count >= 2 else 0.83


def match_speakers_with_voiceprints(speaker_embeddings: dict) -> tuple:
    if not speaker_embeddings:
        return {}, {}
    try:
        import numpy as np
        fingerprints = db.get_all_speakers_with_embeddings()
        if not fingerprints:
            return {}, {}
        mappings, confidence = {}, {}
        for sp_id, emb in speaker_embeddings.items():
            if not emb:
                continue
            emb_v = np.array(emb)
            norm_emb = np.linalg.norm(emb_v)
            if norm_emb == 0:
                continue
            best_match, max_sim, best_count = None, -1.0, 1
            for known_name, info in fingerprints.items():
                known_v = np.array(info["embedding"])
                if len(emb_v) != len(known_v):
                    continue
                norm_k = np.linalg.norm(known_v)
                if norm_k == 0:
                    continue
                sim = float(np.dot(emb_v, known_v) / (norm_emb * norm_k))
                if sim > max_sim:
                    max_sim, best_match, best_count = sim, known_name, info.get("sample_count", 1)
            threshold = get_dynamic_threshold(best_count)
            if best_match and max_sim >= threshold:
                mappings[sp_id] = best_match
                confidence[sp_id] = {"score": round(max_sim, 4), "source": "voiceprint"}
                if max_sim >= 0.85:
                    db.upsert_speaker(best_match, emb, sample_count=1)
        return mappings, confidence
    except Exception as e:
        print(f"⚠️ [LOG] 比对声纹特征库失败: {e}")
        return {}, {}


def pre_filter_noise_speakers(transcript: list) -> dict:
    if not transcript:
        return {}
    stats = {}
    for seg in transcript:
        if sp := seg.get("speaker"):
            stats[sp] = stats.get(sp, "") + seg.get("text", "").strip()
    out = {}
    for sp, full in stats.items():
        cleaned = "".join(c for c in full if c.isalnum())
        if not cleaned or (len(cleaned) <= 15 and all(c in _INTERJECTIONS for c in cleaned)):
            out[sp] = "语气词发言人"
    return out


def split_shownotes(shownotes: str) -> dict:
    if not shownotes:
        return {"episode_content": "", "template_section": "", "episode_names": set(), "template_names": set()}
    ep_lines, tpl_lines, in_tpl = [], [], False
    for line in shownotes.splitlines():
        if not line.strip():
            continue
        if in_tpl or any(kw in line for kw in _TEMPLATE_KWS):
            in_tpl = True
            tpl_lines.append(line)
        else:
            ep_lines.append(line)

    def _names(txt: str) -> set:
        out = set(re.findall(r"@([a-zA-Z0-9_\u4e00-\u9fa5]+)", txt))
        for m in re.findall(r"(?:主持|主播|嘉宾|制作|后期|剪辑|文案|商务|运营)[：:\s]+([a-zA-Z0-9_\u4e00-\u9fa5\s，、]+)", txt):
            out.update(s.strip() for s in re.split(r"[，、\s]+", m) if 0 < len(s.strip()) <= 8)
        return out

    ep_txt, tpl_txt = "\n".join(ep_lines), "\n".join(tpl_lines)
    return {"episode_content": ep_txt, "template_section": tpl_txt, "episode_names": _names(ep_txt), "template_names": _names(tpl_txt)}


def _validate_mappings(llm_mappings: dict, episode_content: str, episode_names: set, template_names: set) -> dict:
    if not llm_mappings:
        return {}
    final, lower_sn = {}, (episode_content or "").lower()
    all_names = episode_names | template_names
    all_lower = {n.lower() for n in all_names}
    for sp_id, matched in llm_mappings.items():
        if not matched or matched == sp_id:
            continue
        ml = matched.lower()
        if ml in all_lower or ml in lower_sn:
            final[sp_id] = matched
        elif hit := next((n for n in all_names if n.lower() in ml or ml in n.lower()), None):
            final[sp_id] = hit
    return final


def batch_infer_speakers(metadata: dict, transcript: list, unmatched_speakers: list, known_mappings: dict, summary_mode: str = None, shownotes_split: dict = None) -> dict:
    if not unmatched_speakers:
        return {}
    shownotes_split = shownotes_split or split_shownotes(metadata.get("shownotes", ""))
    ep_content, tpl_names = shownotes_split["episode_content"], shownotes_split["template_names"]
    samples = [
        f"{known_mappings.get(seg['speaker'], seg['speaker'])}: {seg.get('text', '').strip()}"
        for seg in transcript[:80]
        if seg.get("speaker") and any(c.isalnum() for c in seg.get("text", ""))
    ][:35]
    prompt = (
        f"播客标题：《{metadata.get('title', '未知标题')}》\nShowNotes：\n---\n{ep_content}\n---\n"
        f"常驻候选：{list(tpl_names)}\n前30句：\n---\n" + "\n".join(samples) + "\n---\n"
        f"将未识别标识 {unmatched_speakers} 匹配为真实人名，仅输出纯 JSON 字典如 {{\"SPEAKER_00\": \"张三\"}}，不要 markdown。"
    )
    try:
        raw = call_llm(prompt, summary_mode=summary_mode, label="批量推断与匹配")
        parsed = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip())
        if isinstance(parsed, dict):
            return _validate_mappings(parsed, ep_content, shownotes_split["episode_names"], tpl_names)
    except (LLMError, Exception):
        pass
    return {}


def auto_rename_speakers(task_id: str, metadata: dict, transcript: list, speaker_embeddings: dict):
    task = db.get_task(task_id)
    if not task:
        return
    existing_map = task.get("speaker_mappings", {})
    existing_conf = task.get("speaker_confidence", {})
    all_spks = {seg["speaker"] for seg in transcript if seg.get("speaker")}
    noise_map = pre_filter_noise_speakers(transcript)
    unmatched_emb = {k: v for k, v in (speaker_embeddings or {}).items() if k not in noise_map and k not in existing_map}
    vp_map, vp_conf = match_speakers_with_voiceprints(unmatched_emb)
    known = {**noise_map, **vp_map}
    all_conf = {**existing_conf, **{k: {"score": 1.0, "source": "noise"} for k in noise_map}, **vp_conf}

    unmatched_spks = list(all_spks - set(known) - set(existing_map))
    llm_map = {}
    if unmatched_spks:
        try:
            llm_map = batch_infer_speakers(metadata, transcript, unmatched_spks, {**existing_map, **known}, summary_mode=task.get("summary_mode", "local"))
            all_conf.update({k: {"score": 0.0, "source": "llm"} for k in llm_map})
        except Exception:
            pass
    final = {**known, **llm_map}
    if final:
        db.update_task_field(task_id, speaker_mappings={**final, **existing_map}, speaker_confidence={**all_conf, **existing_conf}, return_row=False)
