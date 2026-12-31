"""Academic spelling for LOKEN's Chinese editorial prose, never source titles or evidence."""
from __future__ import annotations

import re


STYLE = (
    "先看原文和具体任务，保留作者的方法名、模型名与学界习惯的写法。示例不限于 "
    "token、Rectified Flow、Flow Matching、SfM、reward hacking、Self Forcing。"
    "缩写相同时核对作者的全称，不能只按缩写推断。按语义区分，如生成条件用 prompt，分割时可写指定前景点。"
    "技术过程用自然中文讲清谁做了什么，保留光流、微调、蒸馏等成熟译法。"
    "不用英文词序硬译，不堆叠同义译名。中文和英文间留空格。"
    "比较结果要写明评测条件和对照，避免笼统地说最先进。"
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
    # Geometry. Match whole names before the shared suffix, e.g. UDF vs SDF.
    "结构从运动": "SfM", "从运动恢复结构": "SfM", "运动恢复结构": "SfM",
    "非刚性结构从运动": "NRSfM", "非刚性运动恢复结构": "NRSfM",
    "光束法平差": "BA", "捆绑调整": "BA", "光束调整": "BA", "集束调整": "BA", "束调整": "BA",
    "地面真值": "真值", "真实地面真值": "真值",
    "3D凸包溅射（3D Convex Splatting, 3DCS）": "3D Convex Splatting",
    "三维凸包溅射": "3D Convex Splatting", "3D凸包溅射": "3D Convex Splatting",
    "三角形溅射": "Triangle Splatting", "三角形泼溅": "Triangle Splatting",
    "逐泼溅": "逐个 splat", "每个泼溅": "每个 splat", "单个泼溅": "单个 splat",
    "泼溅": "splatting", "溅射": "splatting",
    # Generative modeling and RL. No standalone replacement for 潜在, 稳定, 强制 or 提示.
    "稳定扩散": "Stable Diffusion", "稳定扩散模型": "Stable Diffusion 模型",
    "潜在 DiT": "潜空间 DiT", "潜在扩散 Transformer": "潜空间 DiT",
    "潜在扩散Transformer": "潜空间 DiT", "潜在扩散变换器": "潜空间 DiT",
    "软最大注意力": "softmax attention",
    "扩散强制": "Diffusion Forcing", "扩散强迫": "Diffusion Forcing",
    "自强制": "Self Forcing", "连接自强制（CSF）": "Connected Self Forcing（CSF）",
    "时空自强制（Spatio-Temporal Self-Forcing）": "Spatio-Temporal Self-Forcing",
    "扩散强制（Diffusion Forcing, DF）": "Diffusion Forcing", "模型汤": "model soup",
    "潜在空间": "潜空间", "潜在变量": "潜变量", "潜在代码": "latent code",
    "潜在扩散模型": "LDM", "潜在扩散": "潜空间扩散",
    "潜在表示": "潜空间表示", "潜在特征": "潜空间特征",
    "奖励黑客攻击": "reward hacking", "奖励黑客": "reward hacking",
    "容易遭受奖励黑客攻击": "容易出现 reward hacking", "易受到奖励黑客攻击": "易受 reward hacking 影响",
    "易受奖励黑客攻击": "易受 reward hacking 影响", "奖励黑客现象": "reward hacking", "奖励黑客行为": "reward hacking",
    "野外游戏视频": "游戏实录视频", "野外游戏片段": "游戏实录片段",
    "野外非受控": "非受控", "野外互联网图像": "网络图像", "野外室内和室外": "真实室内外",
    "野外手部图像": "自然场景中的手部图像", "野外人脸": "自然场景中的人脸",
    "野外肖像": "自然场景中的人像", "野外单目说话头部视频": "实拍的单目 talking head 视频",
    "单张野外视频": "一段实拍视频", "非刚性从运动恢复结构": "NRSfM",
    "自滚出": "self-rollout", "滚出": "rollout",
    "分数蒸馏": "score distillation", "得分蒸馏": "score distillation",
    "变分分数蒸馏": "VSD", "变分得分蒸馏": "VSD",
    "测试时缩放": "test-time scaling", "推理时缩放": "inference-time scaling",
    "缩放定律": "scaling law", "缩放法则": "scaling law",
    "训练自由": "免训练", "训练自由方式": "免训练方式", "无训练": "免训练", "无训练管道": "免训练流程",
    "文本提示遵循": "提示词遵循", "负面提示词": "negative prompt",
    "提示遵循": "提示词遵循", "任务提示符": "任务 prompt",
    "负提示符": "negative prompt", "提示符插值": "prompt 插值",
    "预训练检查点": "预训练权重", "模型检查点": "模型 checkpoint",
    "去噪日程": "去噪调度", "噪声日程": "噪声调度", "采样日程": "采样调度",
    "链式思维": "思维链", "训练食谱": "训练方案",
    "动作接地Action Grounding": "action grounding",
    "3D 接地": "3D grounding", "3D接地": "3D grounding", "时间接地": "temporal grounding",
    "视觉接地": "visual grounding", "时空接地": "spatiotemporal grounding",
    "空间接地": "spatial grounding", "语义接地": "semantic grounding",
    "语言接地": "language grounding", "动作接地": "action grounding",
    "物理接地": "physical grounding", "接地到": "映射到",
    "物理接地且": "符合物理规律且", "物理接地又": "符合物理规律又",
    "物理接地的": "符合物理规律的", "物理接地模块": "物理约束模块", "物理接地机制": "物理约束机制", "物理接地变换": "受物理约束的变换",
    "物理接地3D": "基于物理约束的 3D", "物理接地铰接": "符合物理规律的铰接",
    "非受控的野外图像": "非受控条件下拍摄的图像", "非受控野外图像": "非受控条件下拍摄的图像",
    "无约束的野外图像": "非受控条件下拍摄的图像", "非约束野外图像": "非受控条件下拍摄的图像",
    "野外人像": "自然场景中的人像", "野外单目视频": "非受控环境下拍摄的单目视频",
    "说话头部": "talking head", "说话头": "talking head", "谈话头部": "talking head",
    "说话人头部": "talking head", "说话人头": "talking head", "说话人脸": "talking face",
    "新颖视图": "新视角", "新颖视角": "新视角", "新视图合成": "新视角合成",
    "新型视图合成": "新视角合成", "新型视角合成": "新视角合成", "新型视图渲染": "新视角渲染",
    "新颖视图图像": "新视角图像", "新型视图图像": "新视角图像",
    "世界行动模型": "世界动作模型",
    "密集字幕": "dense caption", "缩放律": "scaling law", "缩放规律": "scaling law",
    "数据管道": "数据处理流程", "渲染管道": "渲染管线",
}
for _suffix in ("距离场", "距离函数"):
    for _prefix, _name in (
        ("截断符号", "TSDF"), ("截断有符号", "TSDF"), ("有符号", "SDF"),
        ("带符号", "SDF"), ("符号", "SDF"), ("无符号", "UDF"),
    ):
        _RESEARCH[_prefix + _suffix] = _name
for _stage in ("生成", "标注", "去噪", "扩散", "训练", "构建", "编辑", "推理", "合成", "优化", "增强", "重建", "处理", "仿真", "评估"):
    _RESEARCH[_stage + "管道"] = _stage + "流程"

# A single abbreviation can name different methods. Require both the
# translated modifier and the author's abbreviation, never expand an ID alone.
# For example, compare ThemeStation (2403.15383) and DreamPolish (2411.01602).
_SCORE_METHODS = (
    ("个性化几何感知", "Personalized Geometry-Aware", "PGSD"),
    ("双", "Dual", "DSD"), ("域", "Domain", "DSD"), ("去噪", "Denoised", "DSD"),
    ("稳定", "Stable", "SSD"), ("片段", "Segment", "SSD"), ("自", "Self", "SSD"),
    ("骨架引导", "Skeleton-Guided", "SkelSD"), ("引导", "Guidance", "GSD"),
    ("均匀", "Uniform", "USD"), ("文本一致性", "Textual Coherent", "TCSD"),
    ("耦合", "Coupled", "CSD"), ("因果", "Causal", "CSD"), ("规范", "Canonical", "CSD"),
    ("分类器", "Classifier", "CSD"), ("级联", "Cascaded", "CSD"),
    ("变分风格化", "Variational Stylized", "VSSD"), ("偏好", "Preference", "PSD"),
    ("推理内化", "Reasoning-Internalized", "RISD"), ("高效对抗", "Efficient Adversarial", "EASD"),
    ("对抗", "Adversarial", "ASD"), ("对抗性", "Adversarial", "ASD"),
    ("异步", "Asynchronous", "ASD"), ("联合", "Joint", "JSD"),
    ("排斥潜变量", "Repulsive Latent", "RLSD"), ("无噪声", "Noise-free", "NFSD"),
    ("恢复", "Restoration", "RSD"), ("重噪声", "Renoised", "RSD"),
    ("熵", "Entropic", "ESD"), ("不变", "Invariant", "ISD"),
    ("目标", "Target", "TSD"), ("目标平衡", "Target-Balanced", "TBSD"),
)
_OTHER_METHODS = (
    ("3D线性泼溅", "3D Linear Splatting", "3DLS"),
    ("分层深度引导泼溅", "Hierarchical Depth-Guided Splatting", "HDGS"),
    ("4D点溅射", "4D Point Splatting", "4DPS"),
    ("结构感知占据溅射", "Structure-aware Occupancy Splatting", "SOS"),
    ("广义指数泼溅", "Generalized Exponential Splatting", "GES"),
    ("椭圆加权平均泼溅", "Elliptical Weighted Average Splatting", "EWA"),
    ("光度束调整", "Photometric Bundle Adjustment", "PBA"),
    ("视觉惯性束调整", "Visual-Inertial Bundle Adjustment", "VIBA"),
)
for _cn, _en, _abbr in (
    *((cn + "分数蒸馏", en + " Score Distillation", abbr) for cn, en, abbr in _SCORE_METHODS),
    *_OTHER_METHODS,
):
    for _gloss in (f"（{_abbr}）", f"({_abbr})", f" ({_abbr})"):
        _RESEARCH[_cn + _gloss] = f"{_en}（{_abbr}）"

for _prefix in ("token", "Token", "token ", "Token "):
    _RESEARCH[_prefix + "化为"] = "编码为"
    _RESEARCH[" " + _prefix + "化为"] = "编码为"
    _RESEARCH[_prefix + "化"] = "tokenization"

# Only collapse a gloss that names exactly the same thing. Keep method variants and references.
_GLOSSES = {
    "dense caption": {"dense captions"},
    "Stable Diffusion 模型": {"stable diffusion", "sd"},
    "潜空间 DiT": {"dit", "diffusion transformer", "latent diffusion transformer"},
    "SfM": {"structure-from-motion", "structure from motion"},
    "BA": {"bundle adjustment"}, "LDM": {"ldms", "latent diffusion model", "latent diffusion models"},
    "SDF": {"signed distance function", "signed distance field"},
    "TSDF": {"t-sdf", "truncated signed distance function", "truncated signed distance field"},
    "UDF": {"unsigned distance function", "unsigned distance field"},
    "VSD": {"variational score distillation"}, "Stable Diffusion": {"sd"},
    "test-time scaling": {"tts"}, "scaling law": {"scaling laws"},
    "Self Forcing": {"sf", "self-forcing"}, "Diffusion Forcing": {"df", "diffusion-forcing"},
    "免训练": {"training-free"}, "真值": {"ground truth", "gt"},
    "潜空间": {"latent space"}, "潜变量": {"latent variable", "latent variables"},
    "潜空间表示": {"latent representation", "latent representations"},
    "思维链": {"cot", "chain-of-thought", "chain of thought"},
    "逐个 splat": {"per-splat"}, "3D Convex Splatting": {"3dcs"},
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
_DUPLICATE = re.compile(r"(?<![a-zA-Z])(NeRF|RoPE|VAE|DiT|CFG|MoE|SDS|NRSfM|SfM|BA|TSDF|SDF|UDF|LDM|VSD|SOTA|[234]DGS|token|tokenizer|patch) +\1(?![a-zA-Z])")
_WORD = re.compile(r"[a-zA-Z0-9\u3400-\u9fff]")


_NAME = re.compile(
    r"(?<![a-zA-Z0-9_])(?:"
    + "|".join(re.escape(s) for s in sorted(set(_ALL.values()), key=len, reverse=True) if s.isascii())
    + r"|SOTA|on-policy distillation|prompt|splat|LoRA|MMDiT|ViT|CLIP|U-Net|LLM|VLM|tokens)(?![a-zA-Z0-9_])"
)
_HAN = re.compile(r"[\u3400-\u9fff]")


def _space_name(match: re.Match) -> str:
    s = match.string
    left = " " if match.start() and _HAN.match(s[match.start() - 1]) else ""
    right = " " if _HAN.match(s[match.end():match.end() + 1]) else ""
    return left + match[0] + right


def _literal_use(raw: str, before: str, after: str) -> bool:
    if raw in {"稳定扩散", "稳定扩散模型"}:
        return before.endswith(("使", "保持", "更", "不", "让", "促进", "有助于", "可以", "能够")) or after.startswith(("过程", "速度", "到", "的过程", "系数"))
    if raw == "光束调整":
        return before.endswith(("激", "可见", "激光器", "照明", "探照"))
    if raw == "束调整":
        return before.endswith(("约", "射线", "光线", "激光", "波", "光纤", "结", "光照")) or after.startswith("后的模型")
    if raw == "说话人头部" or raw == "说话人脸":
        return not after.startswith(("合成", "生成", "动画", "基准", "数据集", "模型", "系统", "视频"))
    if raw in {"说话头", "说话人头"}:
        return after.startswith(("像", "部", "发", "脑", "顶", "戴", "痛", "盔"))
    if raw == "密集字幕":
        return before.endswith(("屏幕", "叠加", "字幕组", "对白"))
    if raw.startswith("野外"):
        return before.endswith(("视", "旷", "郊", "田", "自然保护区"))
    if raw == "无训练":
        return before.endswith(("尚", "并", "有或", "再", "暂", "若")) or after.startswith(("数据", "样本", "成本", "开销", "需求", "信号", "资源", "预算", "集可"))
    if raw == "滚出":
        return not (after.startswith(("的", "蒸馏", "采样", "策略", "轨迹")) or before.endswith(("短程", "顺序")))
    if raw in {"溅射", "泼溅"}:
        return before.endswith(("水", "液体", "涂料", "雨滴", "磁控", "离子束", "金属", "飞", "薄膜")) or after.startswith(("镀膜", "沉积", "水花", "液体"))
    if raw == "物理接地":
        return after.startswith(("线", "电阻", "保护", "装置", "端子"))
    if raw == "接地到":
        return before.endswith(("直", "连", "焊"))
    if raw in {"扩散强制", "扩散强迫"}:
        return after.startswith(("要求", "执行", "性", "约束"))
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


# Do not turn everyday superlatives or a news headline into a benchmark claim.
_RANK = re.compile(
    r"最先进(?: *[（(](?:sota|state[ -]of[ -]the[ -]art)[）)])?的?"
    r"(水平的性能|性能水平|性能表现|性能结果|性能|水平|结果|基线|方法|模型|算法)(?: *[（(](?:sota|state[ -]of[ -]the[ -]art)[）)])?",
    re.IGNORECASE,
)
_NAMED_DISTILLATION = re.compile(r"(?:在|在线)策略蒸馏 *[（(](?:OPD|on-policy distillation)[）)]", re.IGNORECASE)


def _research_phrasing(text: str) -> str:
    # Online distillation need not be on-policy. Require the explicit gloss.
    if "策略蒸馏" in text:
        text = _NAMED_DISTILLATION.sub("on-policy distillation", text)
        text = re.sub(r"(?<=的|合|师)在策略蒸馏(?=方法|框架|假设)", "on-policy distillation", text)
    if "最先进" in text:
        text = _RANK.sub(lambda m: "SOTA" + (m[1] if m[1] in {"基线", "模型", "方法", "算法"} else " 水平"), text)
        text = re.sub(r"(?:取得|实现|建立)了?SOTA 水平", "达到 SOTA 水平", text)
        text = re.sub(r"最先进 *[（(](?:S[oO]TA|state-of-the-art)[）)]", "SOTA", text)
    # Token sequences and annotation marks can both be called 标记.
    text = re.sub(
        r"(?<=视觉|图像|文本)标记(?!器|化|指定|目标|位置|区域|指示|符号|标注|框|物|点)(?:（(?:visual )?tokens?）)?",
        " token", text,
    )
    return re.sub(r"(?<=视觉|图像|视频|动作|时空|离散)分词(?!器)化?", " tokenization", text)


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
            fragment = _research_phrasing(fragment)
        formatted = pattern.sub(replace, fragment)
        if formatted != fragment:
            formatted = re.sub(" {2,}", " ", formatted)
        parts[i] = _NAME.sub(_space_name, _DUPLICATE.sub(r"\1", formatted))
    return "".join(parts)


# Keep a multiword method intact when creating a teaser, including partial
# names with a Chinese prefix such as 逐个 splat or context-specific wording.
_PHRASES = {
    "Dual Flow Matching", "Conditional Flow Matching", "on-policy distillation", "bundle adjustment",
    *(part for term in _ALL.values() for part in re.findall(r"[a-zA-Z0-9-]+(?: [a-zA-Z0-9-]+)+", term)),
}
_WORD_OR_TERM = re.compile(
    "|".join(re.escape(s) for s in sorted(_PHRASES, key=len, reverse=True))
    + r"|[a-zA-Z0-9_]+(?:-[a-zA-Z0-9_]+)*"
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
