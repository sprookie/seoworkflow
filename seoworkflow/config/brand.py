from typing import Any, Dict, List

def get_default_brand_profile(product_name: str, main_keyword: str, brand_in: Dict[str, Any] = None) -> Dict[str, Any]:
    if brand_in is None:
        brand_in = {}
    
    # Defaults
    product_name = product_name or "Yieryi"
    main_keyword = main_keyword or "便携智能土壤检测仪"
    
    # 1. Brand Name
    brand_name = brand_in.get("brand_name") or product_name

    # 2. Brand Positioning
    positioning = brand_in.get("positioning") or (
        f"{brand_name} 专注价格中等的{main_keyword}，通过 pH、NPK 与温湿度等指标帮助用户快速判断土壤状态。"
        "Slogan: Precision for a Healthier Life."
    )

    # 3. Brand Tone
    tone_of_voice = brand_in.get("tone_of_voice") or (
        "理性专业 + 友好指导：用“准确、可靠、易用、可校准、认证”等词构建专业感，"
        "同时用“让测试更简单/更健康/更高效”这种面向用户的鼓励式表达。"
        "偏“解决方案式”沟通：围绕具体应用场景讲“你会遇到什么问题—我如何帮你测准”。"
    )

    # 4. Language Style
    language_style = brand_in.get("language_style") or (
        "表达特征：功能与参数优先（多合一、分辨率、ATC 温补、蓝牙/WiFi/APP 监测、校准等）。"
        "场景化说明。信任背书：ISO9001、CE、RoHS、专利、有素人测评视频，tk也有品牌主账号发布大量实拍视频。"
    )

    # 5. Brand Values
    brand_values = brand_in.get("brand_values") or [
        "1、新手友好，让园艺变简单：让每个人都能在家轻松打造园艺空间，用土壤检测帮助新手少踩坑、种得活。",
        "2、科学种植，用数据养好植物：专注土壤关键指标测量（如 pH、养分、温湿度等），让浇水施肥有依据。",
        "3、自研自产，品质可靠：核心技术与生产全链路自研自产，保证检测准确、稳定耐用、长期可信。",
        "4、真实场景出发，好用第一：即插即测、读数直观、便携耐用，适配阳台/庭院/花盆/菜园等家庭使用场景。",
        "5、守护家庭小生态，让生活更绿：通过科学养土改善土壤与植物状态，提升园艺成就感与可持续的绿色生活方式。"
    ]

    # 6. Target Audience
    audience_in = brand_in.get("target_audience") or {}
    target_audience = {
        "client_type": audience_in.get("client_type") or "B2B + B2C 双线，以B2C为主",
        "personas": audience_in.get("personas") or [
            "1) 家用 / 园艺爱好者，园艺新手：25-40岁为主；家庭阳台/庭院种植、室内盆栽、多肉/花卉养护；需求上手简单、即插即测、读数清晰、性价比高。",
            "2) 轻专业 / 小商户：小型农场/温室/苗圃；需求精度可靠、可校准、批次一致性好、抗干扰、耐摔防水、批量采购。"
        ],
        "geo_lang": audience_in.get("geo_lang") or "语种：英语，主推市场美国。"
    }

    # 7. Content Preferences
    content_preferences = brand_in.get("content_preferences") or [
        "1、痛点驱动的解决方案内容（博客主轴）：以园艺新手的真实问题为起点，比如“为什么总是浇不对水/施肥无效/植物黄叶烂根/土不适合某种植物”，再用土壤检测的结果一步步给出判断与解决方案，形成“问题—检测—行动”的闭环。",
        "2、产品融入场景的教学内容：围绕家庭园艺常见场景：阳台盆栽、菜园、小庭院、多肉/花卉等，输出可直接照做的教程（测什么、怎么看、怎么调土/浇水/施肥），让用户感到“测完就知道下一步做什么”。",
        "3、新手成长型内容：用系列化内容陪伴用户从 0 到 1：入门知识（识别土壤状态、基础阈值）、进阶技巧（不同植物的土壤偏好与调整）、常见错误纠正（误判、过度浇水、盲目施肥等）。帮助用户建立信心与复用能力。",
        "4、信任建立与专业背书内容：强调自研自产、检测准确性与稳定性；通过真实用户案例/对比实验/使用前后效果，传达“专业但不复杂、人人可用”的可信感。"
    ]

    return {
        "brand_name": brand_name,
        "positioning": positioning,
        "tone_of_voice": tone_of_voice,
        "language_style": language_style,
        "brand_values": brand_values,
        "target_audience": target_audience,
        "content_preferences": content_preferences
    }
