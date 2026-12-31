"""Academic spelling for LOKEN's Chinese editorial prose, never source titles or evidence."""
from __future__ import annotations

import re


STYLE = (
    "用自然中文解释技术，沿用论文中通行的英文术语和缩写，如 token、tokenizer、patch、"
    "Rectified Flow、Flow Matching、DiT、CFG、RoPE、KV cache、MoE、3DGS。"
    "英文和中文之间留空格，同义术语只写一次。保留微调、光流、蒸馏等通用中文。"
)

# Exact terms shared with news. Qualified phrases must win over their suffixes.
_TERMS = {
    "下一令牌预测": "next-token prediction", "下一词元预测": "next-token prediction",
    "下一个令牌预测": "next-token prediction", "下一个词元预测": "next-token prediction",
    "下一令牌": "下一个 token", "下一词元": "下一个 token",
    "令牌化器": "tokenizer", "令牌器": "tokenizer", "词元化器": "tokenizer",
    "词元器": "tokenizer", "分词器": "tokenizer",
    "令牌化为": "编码为", "词元化为": "编码为",
    "令牌化": "tokenization", "词元化": "tokenization",
    "令牌": "token", "词元": "token",
    "整流流匹配": "Rectified Flow Matching", "整流流": "Rectified Flow",
    "矫正流": "Rectified Flow", "双流匹配": "Dual Flow Matching", "流匹配": "Flow Matching",
    "混合专家": "MoE", "专家混合": "MoE",
    "旋转位置编码": "RoPE", "旋转位置嵌入": "RoPE",
    "低秩适应（LoRA）": "LoRA", "低秩适配（LoRA）": "LoRA",
    "低秩适应(LoRA)": "LoRA", "低秩适配(LoRA)": "LoRA",
    "键值缓存": "KV cache", "键值对缓存": "KV cache",
    "无分类器引导": "CFG", "无分类器指导": "CFG",
    "无分类器自由引导": "CFG", "分类器自由引导": "CFG",
    "神经辐射场": "NeRF", "变分自编码器": "VAE", "变分自动编码器": "VAE",
    "分数蒸馏采样": "SDS", "得分蒸馏采样": "SDS",
    "教师强制": "teacher forcing", "教师强迫": "teacher forcing",
    "归一化流": "Normalizing Flow", "正规化流": "Normalizing Flow",
    "寄存器令牌": "register token", "寄存器词元": "register token",
    "寄存器 token": "register token", "寄存器token": "register token",
    "扩散变换器": "DiT", "扩散变压器": "DiT", "扩散转换器": "DiT",
    "视觉变换器": "Vision Transformer", "扩散 Transformer": "DiT", "扩散Transformer": "DiT",
}
for _gs in ("高斯泼溅", "高斯溅射", "高斯飞溅", "高斯喷溅"):
    _TERMS[_gs] = "Gaussian Splatting"
    for _n, _cn in zip("234", "二三四"):
        for _prefix in (_n + "D", _n + "D ", _cn + "维"):
            _TERMS[_prefix + _gs] = _n + "DGS"

# These words have other meanings in news (software patches, power transformers, etc.).
_RESEARCH = {
    "标记序列": "token 序列", "标记嵌入": "token 嵌入",
    "去标记器": "detokenizer", "去Token化": "detokenization",
    "去 token 化": "detokenization", "反令牌化": "detokenization",
    "标记化器": "tokenizer", "标记化为": "编码为", "标记化": "tokenization",
    "补丁化": "patchification", "补丁": "patch",
    "变换器": "Transformer", "变压器": "Transformer",
    "校正流": "Rectified Flow", "修正流": "Rectified Flow",
    "重流程序（reflow）": "Reflow", "重流": "Reflow",
    "得分匹配": "Score Matching", "分数匹配": "Score Matching",
    "去噪得分匹配": "Denoising Score Matching", "去噪分数匹配": "Denoising Score Matching",
}
for _prefix in ("token", "Token", "token ", "Token "):
    _RESEARCH[_prefix + "化为"] = "编码为"
    _RESEARCH[" " + _prefix + "化为"] = "编码为"
    _RESEARCH[_prefix + "化"] = "tokenization"

# Only collapse a gloss that names exactly the same thing. Keep method variants and references.
_GLOSSES = {
    "CFG": {"classifier-free guidance"},
    "Denoising Score Matching": {"dsm"},
    "Flow Matching": {"fm"}, "Rectified Flow": {"rf", "rectified flows"},
    "MoE": {"mixture of experts", "mixture-of-experts"},
    "DiT": {"dits", "diffusion transformer", "diffusion transformers"},
    "NeRF": {"nerfs"}, "SDS": {"score distillation sampling"},
    "Gaussian Splatting": {"gs"}, "token": {"tokens"},
}
for _dim in ("2D", "3D", "4D"):
    _GLOSSES[_dim + "GS"] = {
        "gs", "gaussian splatting", *(_dim.lower() + s for s in ("-gs", " gs", " gaussian splatting"))
    }


def _pattern(terms: dict[str, str]) -> re.Pattern:
    names = "|".join(map(re.escape, sorted(terms, key=len, reverse=True)))
    return re.compile(rf"(?![校修]正流匹配|重流匹配)({names})(?: *[（(]([a-zA-Z0-9 -]{{1,40}})[）)])?")


_NEWS_PATTERN = _pattern(_TERMS)
_ALL = {**_TERMS, **_RESEARCH}
_PAPER_PATTERN = _pattern(_ALL)
_LITERAL = re.compile(r"(https?://[^\s，。；、）]+|`[^`\n]+`|\$[^$\n]+\$)")
_DUPLICATE = re.compile(r"(?<![a-zA-Z])(NeRF|RoPE|VAE|DiT|CFG|MoE|SDS|[234]DGS|token|tokenizer|patch) +\1(?![a-zA-Z])")
_WORD = re.compile(r"[a-zA-Z0-9\u3400-\u9fff]")


_NAME = re.compile(
    r"(?<![a-zA-Z0-9_])(?:"
    + "|".join(re.escape(s) for s in sorted(set(_ALL.values()), key=len, reverse=True) if s.isascii())
    + r"|LoRA|MMDiT|ViT|CLIP|U-Net|LLM|VLM|tokens)(?![a-zA-Z0-9_])"
)
_HAN = re.compile(r"[\u3400-\u9fff]")


def _space_name(match: re.Match) -> str:
    s = match.string
    left = " " if match.start() and _HAN.match(s[match.start() - 1]) else ""
    right = " " if _HAN.match(s[match.end():match.end() + 1]) else ""
    return left + match[0] + right


def _literal_use(raw: str, before: str, after: str) -> bool:
    if raw == "流匹配":
        return before.endswith(("光", "水", "电", "气"))
    if raw in {"校正流", "修正流"} and before.endswith(("残差", "去噪", "自")):
        return True
    if raw == "校正流":
        return not after.startswith(("变换器", " Transformer", "模型", "动作解码器", "在连续", "将语义", "结合", "与联合"))
    if raw == "修正流":
        return not after.startswith(("模型", "生成", "协同", "将图像", "和 MM-DiT"))
    if raw == "重流":
        return before.endswith(("双", "多", "权")) or after.startswith(("程", "水线"))
    if raw == "变压器":
        return not after.startswith(("架构", "块", "网络", "骨干"))
    if raw == "补丁":
        return before.endswith(("安全", "软件", "漏洞", "系统", "修复", "更新", "安装")) or after.startswith("程序")
    if raw == "令牌":
        return before.endswith(("登录", "身份验证", "访问", "授权", "刷新", "认证", "安全访问")) or after.startswith("桶")
    return raw in {"归一化流", "正规化流", "矫正流"} and after.startswith(("程", "量", "速"))


def research_text(text: str, *, news: bool = False) -> str:
    """Format a plain-text field, retaining citations and word boundaries."""
    pattern = _NEWS_PATTERN if news else _PAPER_PATTERN

    def replace(match: re.Match) -> str:
        term, gloss = match.groups()
        s = match.string
        before, after = s[max(0, match.start() - 6):match.start()], s[match.end(1):match.end(1) + 14]
        if _literal_use(term, before, after):
            return match[0]
        name = _ALL[term]
        if gloss:
            alias = gloss.strip().lower()
            if name == "Gaussian Splatting" and re.fullmatch(r"[234]d[- ]?gs", alias):
                name = alias[0] + "DGS"
            elif alias != name.lower() and alias not in _GLOSSES.get(name, ()):
                name += s[match.end(1):match.end()]
        left = " " if _WORD.match(before[-1:]) and name[0].isascii() else ""
        right = " " if _WORD.match(s[match.end():match.end() + 1]) and name[-1].isascii() and name[-1].isalnum() else ""
        return left + name + right

    if not _HAN.search(text):
        return text
    parts = _LITERAL.split(text)
    for i in range(0, len(parts), 2):
        fragment = parts[i]
        if not news:
            # Visual marks in product announcements and ordinary word segmentation stay Chinese.
            fragment = re.sub(r"(?<=视觉|图像|文本)标记(?!器|化)(?:（(?:visual )?tokens?）)?", " token", fragment)
            fragment = re.sub(r"(?<=视觉|图像|视频|动作|时空|离散)分词(?!器)化?", " tokenization", fragment)
        formatted = pattern.sub(replace, fragment)
        if formatted != fragment:
            formatted = re.sub(" {2,}", " ", formatted)
        parts[i] = _NAME.sub(_space_name, _DUPLICATE.sub(r"\1", formatted))
    return "".join(parts)


_WORD_OR_TERM = re.compile(
    r"Rectified Flow(?: Matching)?|(?:(?:Dual|Conditional) )?Flow Matching|Gaussian Splatting|Normalizing Flow|"
    r"(?:Denoising )?Score Matching|Vision Transformer|KV cache|register token|teacher forcing|next-token prediction|[a-zA-Z0-9_]+(?:-[a-zA-Z0-9_]+)*"
)


def preview(text: str, limit: int) -> str:
    """Normalize before shortening so the preview cannot cut a term in half."""
    clean = " ".join(research_text(str(text or "")).split())
    if len(clean) <= limit:
        return clean
    end = limit - 1
    for match in _WORD_OR_TERM.finditer(clean):
        if match.start() >= end:
            break
        if match.end() > end:
            end = match.start() or match.end()
            break
    return clean[:end].rstrip("，；。,:; ") + "…"


def editorial_copy(data, fields: set[str], *, news: bool = False):
    """Copy only the display version. Call after validating the original payload.

    A selected key holds prose, a list of strings or a map of text fields.
    Keep metadata (including URLs, IDs and titles of cited works) verbatim.
    """
    def visit(value, selected=False):
        if isinstance(value, dict):
            return {k: visit(v, selected or k in fields) for k, v in value.items()}
        if isinstance(value, list):
            return [visit(v, selected) for v in value]
        if selected and isinstance(value, str):
            return research_text(value, news=news)
        return value

    return visit(data)
