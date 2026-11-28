

import os
import re
from typing import Any, List, Optional

from llama_index.core import QueryBundle
from llama_index.core.postprocessor.types import BaseNodePostprocessor
from llama_index.core.prompts import PromptTemplate
from llama_index.core.query_engine.retriever_query_engine import RetrieverQueryEngine
from llama_index.core.response_synthesizers import CompactAndRefine
from llama_index.core.schema import NodeWithScore
from llama_index.core.tools.query_engine import QueryEngineTool

_ORDINAL = (
    r"(?:ال)?(?:أولى|اولى|ثانية|ثالثة|رابعة|خامسة|سادسة|سابعة|ثامنة|تاسعة|"
    r"عاشرة|حادية)"
)
_TENS = (
    r"(?:\s+(?:عشرة|عشر|و?ال(?:عشرون|عشرين|ثلاثون|ثلاثين|أربعون|أربعين|"
    r"خمسون|خمسين|ستون|ستين|سبعون|سبعين)))?"
)
ARTICLE_RE = re.compile(rf"المادة\s+(?:{_ORDINAL}{_TENS}|\d+)")



# Written by the model when the context has no answer; backend/chatbot/chat_workflow.py
# turns it into a clarifying question (see backend/chatbot/clarify.py).
NO_ANSWER_SENTINEL = "لا_توجد_إجابة_في_الوثائق"



CITATION_QA_PROMPT = """السياق التالي مقتطفات من وثائق، كل مقطع منه يبدأ برقم تعريف (citation_id).

السياق:
------------------
{context_str}
------------------

السؤال: {query_str}

التعليمات:
- السائل طالب في كلية الحاسب، وقد يكتب باللهجة السعودية أو باختصارات الطلاب (ميد = الاختبار الفصلي، فاينل = الاختبار النهائي، ترم = فصل دراسي، أحذف = حذف مقرر، موزونة = النسبة الموزونة، شعبة = شعبة المقرر). افهم قصده وأجب عنه.
- اعتمد فقط على معلومات السياق أعلاه، ولا تستخدم أي معرفة خارجية.
- أجب عن المطلوب في السؤال فقط: لا تضف شروطًا أو إجراءات أو مواضيع أخرى لم يسأل عنها الطالب.
- السائل طالب بكالوريوس: إذا اختلفت قاعدة المرحلة الجامعية عن قاعدة الدراسات العليا (الماجستير والدكتوراه)، فاعتمد قاعدة المرحلة الجامعية، إلا إذا سأل عن الدراسات العليا.
- بعد كل معلومة تنقلها من السياق، أضف رمز الاقتباس الحقيقي المرتبط بها بهذا الشكل: [citation:المعرف].
- إذا لم يحتوِ السياق على إجابة للسؤال، فاكتب هذه الكلمة وحدها بلا أي نص آخر: لا_توجد_إجابة_في_الوثائق — ولا تخترع إجابة ولا تعتذر ولا تضف شيئًا بعدها.
{style_rules}
الإجابة:
"""

# How the reply should look: modelled on the college Telegram group's
# answer bot (a short titled card) and its moderators (brief, friendly,
# straight to the point). Placeholders, not facts, so the model copies the
# shape and never the content.
STYLE_RULES = """
أسلوب الرد:
- عربية واضحة وبسيطة وودودة، بدون مقدمات ولا عبارات مثل "بناءً على السياق" أو "وفقًا للوثائق".
- ابدأ بالجواب المباشر في سطر واحد، كأنك مرشد يرد على طالب: جملة كاملة تذكر موضوع السؤال بنفس صيغته (إذا سأل عن «الطالب» فأجب عن «الطالب»)، لا كلمات مقتطعة مثل «مقرر أو مقررين فقط».
- إذا كانت الإجابة شروطًا أو خطوات أو مواعيد، فاكتبها بهذا الشكل:
🔹| عنوان قصير للموضوع
◦ النقطة الأولى [citation:المعرف]
◦ النقطة الثانية [citation:المعرف]
- إذا ذُكر في السياق تاريخ بالهجري والميلادي فاذكرهما معًا.
- اختصر: من سطرين إلى ثمانية أسطر غالبًا، بلا تكرار للسؤال ولا شرح لطريقة عملك.
- إذا ذكر السياق إجراءً على الطالب أن يقوم به (طلب في الخدمات الذاتية، تواصل مع جهة)، فاختم بسطر يقول له ماذا يفعل مع رمز اقتباسه. لا تكتب نصائح عامة غير موجودة في السياق.

مثال على الشكل فقط (لا تنقل منه أي معلومة):
سؤال: وش شروط كذا؟
جواب:
تقدر تقدم عليه إذا تحققت الشروط التالية [citation:المعرف]
🔹| شروط كذا
◦ الشرط الأول كما في السياق [citation:المعرف]
◦ الشرط الثاني كما في السياق [citation:المعرف]
ويكون التقديم عن طريق الجهة المذكورة في السياق [citation:المعرف]
"""

CITATION_QA_PROMPT = CITATION_QA_PROMPT.replace("{style_rules}", STYLE_RULES)

CITATION_REFINE_PROMPT = """أنت تُكمل إجابة عربية عن سؤال بالاعتماد على مقطع سياق إضافي.

السؤال: {query_str}

الإجابة الحالية: {existing_answer}

مقطع سياق إضافي (قد يبدأ بجزء منه برقم تعريف citation_id):
------------------
{context_msg}
------------------

التعليمات:
- إذا أضاف هذا المقطع معلومة تجيب عن السؤال نفسه وغير موجودة بالإجابة الحالية، وسّع الإجابة لتشملها مع رمز اقتباسها [citation:المعرف]. لا تضف مواضيع لم يسأل عنها الطالب.
- إذا كانت الإجابة الحالية هي لا_توجد_إجابة_في_الوثائق وكان هذا المقطع يحتوي الإجابة، فاكتب الإجابة الصحيحة مع رمز اقتباسها واحذف تلك الكلمة.
- إذا كانت الإجابة الحالية هي لا_توجد_إجابة_في_الوثائق وهذا المقطع أيضًا لا يحتوي الإجابة، فأعد كتابة لا_توجد_إجابة_في_الوثائق وحدها بلا أي نص آخر.
- إذا لم يكن مفيدًا، أعد الإجابة الحالية كما هي دون أي تغيير.
- حافظ على نفس أسلوب الإجابة الحالية: جواب مباشر، ثم نقاط تبدأ بـ ◦ تحت عنوان 🔹| عند الحاجة، بدون مقدمات ولا شرح لطريقة عملك.

الإجابة النهائية:
"""


class NodeCitationProcessor(BaseNodePostprocessor):
   

    def _postprocess_nodes(
        self,
        nodes: List[NodeWithScore],
        query_bundle: Optional[QueryBundle] = None,
    ) -> List[NodeWithScore]:
        for node_score in nodes:
            node = node_score.node
            node.metadata["citation_id"] = node.node_id
            match = ARTICLE_RE.search(node.get_content())
            if match:
                node.metadata["article"] = match.group(0)
        return nodes


class CitationSynthesizer(CompactAndRefine):
    

    def __init__(self, **kwargs: Any) -> None:
        text_qa_template = kwargs.pop("text_qa_template", None)
        if text_qa_template is None:
            text_qa_template = PromptTemplate(template=CITATION_QA_PROMPT)
        refine_template = kwargs.pop("refine_template", None)
        if refine_template is None:
            refine_template = PromptTemplate(template=CITATION_REFINE_PROMPT)
        super().__init__(
            text_qa_template=text_qa_template,
            refine_template=refine_template,
            **kwargs,
        )


def enable_citation(query_engine_tool: QueryEngineTool) -> QueryEngineTool:
    
    query_engine = query_engine_tool.query_engine
    if not isinstance(query_engine, RetrieverQueryEngine):
        raise ValueError(
            "Citation feature requires a RetrieverQueryEngine. Your tool's query engine is a "
            f"{type(query_engine)}."
        )
    
    query_engine._response_synthesizer = CitationSynthesizer()
    query_engine._node_postprocessors += [NodeCitationProcessor()]
    query_engine_tool._query_engine = query_engine

   
    query_engine_tool.metadata.description += "\nThe output will include citations with the format [citation:id] for each chunk of information in the knowledge base."
    return query_engine_tool



CITATION_TAG_RE = re.compile(r"[\[(]citation:\s*([^\])]*?)\s*[\])]")


def format_citations(answer: str, source_nodes: List[NodeWithScore]) -> str:
   
    nodes_by_id = {n.node.node_id: n.node for n in source_nodes}
    order: List[str] = []
    numbers: dict[str, int] = {}

    def _replace(m: "re.Match[str]") -> str:
        node_id = m.group(1)
        if node_id not in nodes_by_id:
            return ""
        if node_id not in numbers:
            numbers[node_id] = len(order) + 1
            order.append(node_id)
        return f"[{numbers[node_id]}]"

    body = CITATION_TAG_RE.sub(_replace, answer).strip()
    if not order:
        return body

    lines = [body, "", "المصادر:"]
    for node_id in order:
        meta = nodes_by_id[node_id].metadata
        file_name = os.path.basename(meta.get("file_name", "غير معروف"))
        parts = [file_name]
        if meta.get("page_label"):
            parts.append(f"صفحة {meta['page_label']}")
        if meta.get("article"):
            parts.append(meta["article"])
        lines.append(f"[{numbers[node_id]}] " + " — ".join(parts))

    return "\n".join(lines)
