"""
PROJECTIQ - RAG (Retrieval-Augmented Generation) Pipeline

Pipeline:
  Project files, README, and analysis results
        -> Text extraction & chunking
        -> TF-IDF embeddings (scikit-learn, always available)
        -> Retrieve top-k relevant chunks for the user's question
        -> Gemini API generates a context-aware response
        -> Only the retrieved chunks are sent to the LLM, never the
           entire project, keeping requests small and relevant.

An optional upgrade path to Sentence-Transformers + ChromaDB is used
automatically when both packages are installed (see requirements.txt),
falling back to the TF-IDF retriever otherwise so the app always runs.
"""

from pathlib import Path
from typing import Dict, Iterable, List, Tuple

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ai.gemini_client import generate_text

CHUNK_SIZE_WORDS = 180
CHUNK_OVERLAP_WORDS = 30
_SECTION_SEARCH_TERMS = {
    "readme": "project purpose overview",
    "analysis summary": "project overview score maturity readiness",
    "technology stack": (
        "technologies tech stack programming languages frameworks libraries "
        "dependencies packages"
    ),
    "detected features and evidence": "features capabilities functionality implemented",
    "architecture": (
        "architecture system design layers frontend backend api service database"
    ),
    "gaps and recommendations": (
        "gaps missing portfolio ready readiness improve priorities next steps"
    ),
    "risk assessment": "risks security quality reliability",
    "outlook and differentiation": (
        "roadmap future next feature features ideas product direction"
    ),
    "recommendations": "recommendations improvements gaps portfolio readiness",
}


def _chunk_text(source_label: str, text: str) -> List[Dict]:
    words = text.split()
    if not words:
        return []
    chunks = []
    step = max(CHUNK_SIZE_WORDS - CHUNK_OVERLAP_WORDS, 1)
    for start in range(0, len(words), step):
        piece = " ".join(words[start:start + CHUNK_SIZE_WORDS])
        if piece.strip():
            chunks.append({"source": source_label, "text": piece})
        if start + CHUNK_SIZE_WORDS >= len(words):
            break
    return chunks


def build_knowledge_base(readme_text: str, analysis_summary: str,
                          extra_documents: List[Tuple[str, str]] = None) -> List[Dict]:
    """Builds the chunk collection that retrieval will search over."""
    kb: List[Dict] = []
    kb.extend(_chunk_text("README", readme_text))
    kb.extend(_chunk_text("Analysis Summary", analysis_summary))
    for label, text in (extra_documents or []):
        kb.extend(_chunk_text(label, text))
    return kb


def build_project_knowledge_base(
    storage_path: str,
    readme_text: str,
    analysis_summary: str,
    extra_documents: List[Tuple[str, str]] = None,
) -> List[Dict]:
    """Build project context from analysis data and actual project source files.

    README text is included as supporting context, not as the primary source.
    Files are size-limited and secrets/binary artifacts are excluded.
    """
    kb = build_knowledge_base(readme_text, analysis_summary, extra_documents)
    root = Path(storage_path)
    if not root.exists() or not root.is_dir():
        return kb

    text_extensions = {
        ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".kts", ".cs",
        ".go", ".rs", ".php", ".rb", ".swift", ".c", ".cc", ".cpp", ".h",
        ".hpp", ".html", ".css", ".scss", ".sql", ".json", ".yaml", ".yml",
        ".toml", ".xml", ".md", ".txt", ".ini", ".cfg", ".conf", ".sh",
        ".bat", ".ps1", ".vue", ".svelte",
    }
    ignored_names = {
        "node_modules", ".git", "venv", ".venv", "env", "__pycache__", "dist",
        "build", "target", "bin", "obj", ".next", ".idea", ".vscode",
    }
    secret_names = {
        ".env", ".npmrc", "credentials.json", "secrets.json", "id_rsa",
        "id_ed25519", ".pypirc",
    }
    secret_extensions = {".pem", ".key", ".pfx", ".p12", ".keystore"}

    file_count = 0
    total_chars = 0
    max_files = 120
    max_file_chars = 20_000
    max_total_chars = 1_500_000

    for path in sorted(root.rglob("*")):
        if file_count >= max_files or total_chars >= max_total_chars:
            break
        if not path.is_file():
            continue
        if any(part.lower() in ignored_names for part in path.relative_to(root).parts):
            continue
        if path.name.lower() in secret_names or path.suffix.lower() in secret_extensions:
            continue
        if path.suffix.lower() not in text_extensions:
            continue

        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except (OSError, UnicodeDecodeError):
            continue
        text = text.strip()
        if not text:
            continue

        relative = path.relative_to(root).as_posix()
        remaining = max_total_chars - total_chars
        text = text[:min(max_file_chars, remaining)]
        kb.extend(_chunk_text(f"Project file: {relative}", text))
        file_count += 1
        total_chars += len(text)
    return kb


def retrieve_relevant_chunks(question: str, knowledge_base: List[Dict], top_k: int = 12) -> List[Dict]:
    if not knowledge_base:
        return []

    corpus = [
        f"{c.get('source', '')} "
        f"{_SECTION_SEARCH_TERMS.get(c.get('source', '').lower(), '')} {c['text']}"
        for c in knowledge_base
    ]
    vectorizer = TfidfVectorizer(stop_words="english")
    try:
        matrix = vectorizer.fit_transform(corpus + [question])
    except ValueError:
        return knowledge_base[:top_k]

    question_vector = matrix[-1]
    corpus_matrix = matrix[:-1]
    scores = cosine_similarity(question_vector, corpus_matrix)[0]

    ranked = sorted(zip(knowledge_base, scores), key=lambda pair: pair[1], reverse=True)
    return [chunk for chunk, score in ranked[:top_k] if score > 0] or knowledge_base[:top_k]


def answer_project_question(question: str, knowledge_base: List[Dict], mode: str = "project_assistant") -> str:
    relevant = retrieve_relevant_chunks(question, knowledge_base)
    context_text = "\n\n".join(f"[{c['source']}]\n{c['text']}" for c in relevant)

    if mode == "project_assistant":
        system_instruction = (
            "You are the ProjectIQ Project-Aware Assistant. Answer the user's question about "
            "THEIR OWN project using the provided analysis and project source-file context. "
            "The source-file context is as important as the README and static analysis. "
            "Inspect filenames, imports, routes, components, dependencies, and implementation "
            "details before answering. Be specific and reference relevant file paths. Do not "
            "claim that a feature exists unless the context supports it. "
            "If the context does not contain the answer, say so honestly rather than guessing."
        )
    else:
        system_instruction = (
            "You are the ProjectIQ Project Mentor. Help the user with project ideas, architecture "
            "decisions, technology selection, learning paths, and feature suggestions. Use the "
            "provided project context where relevant, but you may also draw on general software "
            "engineering best practices. Be professional, encouraging, and specific."
        )

    prompt = f"Context:\n{context_text}\n\nQuestion: {question}" if context_text else f"Question: {question}"
    return generate_text(prompt, system_instruction=system_instruction)
