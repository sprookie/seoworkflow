import json
import asyncio
import uuid
from typing import Any, Dict, List, Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.types import interrupt

from seoworkflow.state import BlogState, GraphContext
from seoworkflow.adapters.llm_client import get_client, LLMClient
from seoworkflow.prompts import (
    GENERATE_CANDIDATES_PROMPT,
    GENERATE_DRAFT_PROMPT,
    USER_REVISION_PROMPT,
    ANALYZE_IMAGES_PROMPT,
)

# System prompt establishing the LLM's role across the entire workflow conversation
_WORKFLOW_SYSTEM_PROMPT = """你是一名资深SEO内容策略专家和写作专家，拥有10年Google SEO实战经验，精通E-E-A-T原则。
你将协助用户完成从选题→生文→修改的完整SEO博客创作流程。
请保持整个对话中风格和上下文的一致性，每一步都基于之前的讨论来推进。"""


def _has_value(data: Any) -> bool:
    if data is None:
        return False
    if isinstance(data, (str, list, dict, set, tuple)):
        return len(data) > 0
    return True


def _serialize_messages(messages: List[Any]) -> List[Dict[str, str]]:
    """Serialize langchain message objects to dicts for state storage."""
    result = []
    for msg in messages:
        if isinstance(msg, SystemMessage):
            result.append({"role": "system", "content": msg.content})
        elif isinstance(msg, AIMessage):
            result.append({"role": "assistant", "content": msg.content})
        elif isinstance(msg, HumanMessage):
            result.append({"role": "user", "content": msg.content})
        elif isinstance(msg, dict):
            result.append(msg)
    return result


def _deserialize_messages(history: Optional[List[Dict[str, str]]]) -> List[Any]:
    """Deserialize dicts from state back to langchain message objects."""
    if not history:
        return []
    messages: List[Any] = []
    for msg in history:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        if role == "system":
            messages.append(SystemMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))
        else:
            messages.append(HumanMessage(content=content))
    return messages


def parse_json_output(text: str) -> Any:
    """Simple JSON parser that handles Markdown code blocks."""
    text = text.strip()
    if "```" in text:
        lines = text.split("\n")
        new_lines = []
        in_block = False
        for line in lines:
            sline = line.strip()
            if sline.startswith("```"):
                in_block = not in_block
                continue
            if in_block:
                new_lines.append(line)
        if new_lines:
            text = "\n".join(new_lines)

    start_brace = text.find("{")
    start_bracket = text.find("[")
    
    start = -1
    if start_brace != -1 and start_bracket != -1:
        start = min(start_brace, start_bracket)
    elif start_brace != -1:
        start = start_brace
    elif start_bracket != -1:
        start = start_bracket
        
    if start != -1:
        text = text[start:]
        end_brace = text.rfind("}")
        end_bracket = text.rfind("]")
        end = max(end_brace, end_bracket)
        if end != -1:
            text = text[:end+1]

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


async def _get_client(runtime) -> LLMClient:
    try:
        ctx = getattr(runtime, "context", None)
        if ctx and isinstance(ctx, dict) and ctx.get("client"):
            return ctx["client"]
    except Exception:
        pass
    return await get_client()


def _get_provider(state: BlogState, reasoner: bool = False) -> str:
    """Determine which provider to use based on state and task complexity."""
    base = state.get("model_provider", "openrouter_claude")
    print(f"[DEBUG] _get_provider input: {base}, reasoner: {reasoner}")
    if base.startswith("deepseek"):
        if reasoner:
            return "deepseek_reasoner"
        return "deepseek_chat"
    return base


def _get_language_instruction(state: BlogState) -> str:
    lang = (state.get("language") or "en").strip().lower()
    if lang.startswith("zh"):
        return "请使用中文(Simplified Chinese)进行输出。"
    if lang.startswith("ja"):
        return "日本語で出力してください。"
    if lang.startswith("ko"):
        return "한국어로 출력해 주세요."
    if lang.startswith("es"):
        return "Por favor, escribe en español."
    if lang.startswith("fr"):
        return "Veuillez écrire en français."
    if lang.startswith("de"):
        return "Bitte auf Deutsch schreiben."
    if lang.startswith("it"):
        return "Per favore scrivi in italiano."
    if lang.startswith("pt"):
        return "Por favor, escreva em português."
    return "Please output in English."


async def n0_create_task(state: BlogState) -> BlogState:
    task_id = state.get("task_id") or str(uuid.uuid4())
    print(f"[DEBUG] n0_create_task State Model Provider: {state.get('model_provider')}")
    return {"task_id": task_id, "logs": ["n0_任务创建"]}


async def n4_generate_candidates(state: BlogState, runtime) -> BlogState:
    """Generate 10 topic candidates based on user input."""
    auto_mode = state.get("auto_mode", False)

    # Check if we have a selected_topic from resume
    if state.get("selected_topic"):
        return {
            "final_topic": state["selected_topic"],
            "logs": ["n4_选题生成(用户已选择)"]
        }

    # Check if we already have final_topic
    if _has_value(state.get("final_topic")):
        return {"logs": ["n4_选题生成(已完成)"]}

    # Check if we already have candidates (from previous run)
    existing_candidates = state.get("candidate_topics", [])
    prior_msgs = _deserialize_messages(state.get("conversation_history"))

    if not existing_candidates:
        client = await _get_client(runtime)
        provider = _get_provider(state, reasoner=False)

        prompt = GENERATE_CANDIDATES_PROMPT.format(
            product_name=state.get("product_name", ""),
            main_keyword=state.get("main_keyword", ""),
            country=state.get("country", "US"),
            language=state.get("language", "en")
        )

        lang_inst = _get_language_instruction(state)
        user_content = f"{prompt}\n\n{lang_inst}"

        # Build messages: SystemMessage (role) + prior context + this request
        messages = [SystemMessage(content=_WORKFLOW_SYSTEM_PROMPT)] + prior_msgs + [HumanMessage(content=user_content)]

        raw_resp = await client.one_step_chat(messages, provider=provider)

        # Save full conversation so far (without system - it's always prepended)
        prior_msgs.append(HumanMessage(content=user_content))
        prior_msgs.append(AIMessage(content=raw_resp))

        parsed = parse_json_output(raw_resp)
        candidates = []
        if isinstance(parsed, list):
            candidates = parsed
        elif isinstance(parsed, dict) and "items" in parsed:
            candidates = parsed["items"]
    else:
        candidates = existing_candidates

    # Auto mode: select first topic automatically
    if auto_mode:
        final_topic = candidates[0] if candidates else {}
        selection_content = f"用户选择了选题：{json.dumps(final_topic, ensure_ascii=False, default=str)}"
        prior_msgs.append(HumanMessage(content=selection_content))
        return {
            "candidate_topics": candidates,
            "final_topic": final_topic,
            "conversation_history": _serialize_messages(prior_msgs),
            "logs": ["n4_选题生成(自动模式)"]
        }

    # Manual mode: let user select topic via interrupt
    resp = interrupt(
        {
            "type": "topic_selection",
            "candidate_topics": candidates,
            "msg": "请从以下10个选题中选择最满意的一个，系统将根据您的选择生成文章。",
        }
    )

    selected_topic = None
    if isinstance(resp, dict):
        selected_topic = resp.get("selected_topic")

    if not selected_topic and candidates:
        selected_topic = candidates[0]

    # Record the selection as a HumanMessage
    selection_content = f"用户选择了选题：{json.dumps(selected_topic, ensure_ascii=False, default=str)}"
    prior_msgs.append(HumanMessage(content=selection_content))

    return {
        "candidate_topics": candidates,
        "final_topic": selected_topic,
        "conversation_history": _serialize_messages(prior_msgs),
        "logs": ["n4_选题生成(用户选择)"]
    }


async def n8_generate_draft(state: BlogState, runtime) -> BlogState:
    """Generate article draft, continuing the multi-turn conversation from topic selection."""
    if _has_value(state.get("draft_en")):
        return {"logs": ["n8_生文"]}

    client = await _get_client(runtime)
    provider = _get_provider(state, reasoner=False)
    prior_msgs = _deserialize_messages(state.get("conversation_history"))

    final_topic = state.get("final_topic", {})

    prompt = GENERATE_DRAFT_PROMPT.format(
        title=final_topic.get("title", ""),
        main_keyword=state.get("main_keyword", ""),
        summary=final_topic.get("summary", ""),
        product_name=state.get("product_name", ""),
        country=state.get("country", "US"),
        language=state.get("language", "en")
    )

    lang_inst = _get_language_instruction(state)
    user_content = f"{prompt}\n\n{lang_inst}"

    # SystemMessage + full prior conversation + this request
    messages = [SystemMessage(content=_WORKFLOW_SYSTEM_PROMPT)] + prior_msgs + [HumanMessage(content=user_content)]

    raw_resp = await client.one_step_chat(messages, provider=provider)

    prior_msgs.append(HumanMessage(content=user_content))
    prior_msgs.append(AIMessage(content=raw_resp))

    content_md = raw_resp.strip()

    return {
        "draft_en": content_md,
        "draft_en_raw": raw_resp,
        "conversation_history": _serialize_messages(prior_msgs),
        "logs": ["n8_生文"]
    }


async def n9b_user_prompt_revision(state: BlogState, runtime) -> BlogState:
    """Allow user to provide revision prompts for the draft."""
    draft = state.get("draft_en") or ""

    # Check if auto_mode - skip user interaction
    if state.get("auto_mode", False):
        return {"draft_v3": draft, "logs": ["n9b_用户修改(一键跑通模式-跳过)"]}

    # Check if we already have draft_v3 (already processed)
    if _has_value(state.get("draft_v3")):
        return {"draft_v3": state.get("draft_v3"), "logs": ["n9b_用户修改(已完成)"]}

    prompt_user = state.get("user_revision_prompt")

    if not prompt_user:
        resp = interrupt(
            {
                "type": "user_revision",
                "current_draft": draft,
                "candidate_topics": state.get("candidate_topics", []),
                "final_topic": state.get("final_topic", {}),
                "msg": "文章已生成。你可以在下方输入修改要求（如：增加更多案例、调整语气等），或直接留空继续。",
            }
        )
        if isinstance(resp, dict):
            prompt_user = (resp.get("user_revision_prompt") or "").strip()

    # If user provided no revision prompt, use the original draft directly
    if not prompt_user:
        print("[n9b] No revision prompt provided, using original draft")
        return {"draft_v3": draft, "logs": ["n9b_用户修改(无修改-使用原文)"]}

    # User provided revision prompt - continue multi-turn conversation
    client = await _get_client(runtime)
    provider = _get_provider(state, reasoner=False)
    prior_msgs = _deserialize_messages(state.get("conversation_history"))

    user_content = f"用户对文章提出了以下修改要求，请基于你之前生成的文章进行修改：\n\n修改要求：{prompt_user}\n\n请直接输出修改后的完整Markdown文章。保持原有的E-E-A-T风格、SEO优化结构和整体语气。"

    # SystemMessage + full prior conversation + revision request
    messages = [SystemMessage(content=_WORKFLOW_SYSTEM_PROMPT)] + prior_msgs + [HumanMessage(content=user_content)]

    raw_resp = await client.one_step_chat(messages, provider=provider)

    prior_msgs.append(HumanMessage(content=user_content))
    prior_msgs.append(AIMessage(content=raw_resp))

    return {
        "draft_v3": raw_resp,
        "conversation_history": _serialize_messages(prior_msgs),
        "logs": ["n9b_用户修改(已应用)"],
    }


async def n9c_auto_generate_images(state: BlogState, runtime) -> BlogState:
    """Auto-generate images for the article if enabled.

    Calls backend API which handles:
    1. Image generation via OpenRouter
    2. S3 upload of generated images
    Returns S3 keys for use in Notion publishing.
    """
    if not state.get("auto_generate_images"):
        return {"logs": ["n9c_自动配图(跳过)"]}

    if _has_value(state.get("generated_images")):
        return {"logs": ["n9c_自动配图(已完成)"]}

    import httpx
    import os

    backend_url = os.getenv("BACKEND_URL", "http://localhost:8001")
    api_key = os.getenv("BACKEND_API_KEY") or os.getenv("OPENROUTER_API_KEY")

    if not api_key:
        print("[ERROR] No API Key found for image generation")
        return {"logs": ["n9c_自动配图(失败:无Key)"]}

    current_draft = state.get("draft_v3") or state.get("draft_en") or ""
    draft_sample = current_draft[:10000]

    # Use text model to analyze and generate image prompts
    client = await _get_client(runtime)
    try:
        raw_resp = await client.one_step_chat(
            [{"role": "user", "content": f"{ANALYZE_IMAGES_PROMPT}\n\nDraft Content (Partial):\n{draft_sample}"}],
            provider="openrouter_claude"
        )
    except Exception as e:
        print(f"[ERROR] Image prompt generation failed: {e}")
        return {"logs": [f"n9c_自动配图(分析失败:{e})"]}

    prompts = parse_json_output(raw_resp)
    if not isinstance(prompts, list):
        prompts = []

    prompts = prompts[:3]
    generated_urls: list[str] = []

    image_model = state.get("image_model_name") or "google/gemini-3.1-flash-image-preview"

    print(f"[n9c] Calling backend API at {backend_url}/generate-internal for {len(prompts)} prompts")

    async with httpx.AsyncClient(timeout=120.0) as http_client:
        for i, p in enumerate(prompts):
            # Extract prompt string: p may be str or dict like {"prompt": "..."} 
            if isinstance(p, dict):
                prompt_text = p.get("prompt") or p.get("text") or p.get("description") or str(p)
            else:
                prompt_text = str(p)
            print(f"[n9c] Prompt {i}: {prompt_text[:100]}...")
            try:
                resp = await http_client.post(
                    f"{backend_url}/generate-internal",
                    json={
                        "prompt": prompt_text,
                        "model_name": image_model,
                        "input_images": [],
                        "user_id": state.get("user_id"),
                        "organization_id": state.get("organization_id"),
                    },
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    generated_urls.extend(data.get("images", []))
                    print(f"[n9c] Prompt {i} generated {len(data.get('images', []))} images")
                else:
                    print(f"[ERROR] Image gen API failed for prompt {i}: {resp.status_code} - {resp.text}")
            except Exception as e:
                print(f"[ERROR] Image gen request failed for prompt {i}: {e}")

    return {
        "image_prompts": prompts,
        "generated_images": generated_urls,
        "logs": [f"n9c_自动配图({len(generated_urls)}张)"],
    }


async def n11_publish_and_archive(state: BlogState, runtime) -> BlogState:
    """Generate publish request for Notion.

    In manual mode (non-auto), asks user to confirm before publishing.
    """
    final_article = state.get("draft_v3") or state.get("draft_en") or ""
    images = state.get("generated_images", [])
    product_name = state.get("product_name", "Untitled")
    main_keyword = state.get("main_keyword", "")

    first_image = images[0] if images else None

    # Non-auto mode: ask user to confirm before publishing
    if not state.get("auto_mode", False):
        resp = interrupt(
            {
                "type": "publish_confirmation",
                "final_article": final_article,
                "generated_images": images,
                "title": f"{product_name} - {main_keyword}",
                "msg": "文章和配图已准备就绪，请确认是否发布到 Notion。",
            }
        )
        # User can cancel publishing
        if isinstance(resp, dict):
            if resp.get("action") == "cancel":
                return {"logs": ["n11_发布归档(用户取消)"]}

    logs = ["n11_发布归档"]
    publish_info = {
        "action": "publish",
        "platforms": ["notion"],
        "content": {
            "title": f"{product_name} - {main_keyword}",
            "text": final_article,
            "image_path": first_image,
        },
    }
    logs.append("生成发布请求: Notion")

    return {"publish_info": publish_info, "final_article": final_article, "logs": logs}
