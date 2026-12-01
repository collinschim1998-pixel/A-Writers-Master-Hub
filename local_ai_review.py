"""A Writers Master Hub local writing-pattern *review*, not an AI authorship detector.

No network calls, no external services, and no inference of a true AI percentage.
This intentionally conservative heuristic helps reviewers locate formulaic or repetitive
writing; it cannot reliably distinguish human from machine authorship.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import mean, pstdev
from zipfile import ZipFile, BadZipFile
import re
import xml.etree.ElementTree as ET

LOCAL_EXTENSIONS = frozenset({'.txt', '.docx', '.pdf', '.pptx'})
MAX_REVIEW_BYTES = 6 * 1024 * 1024
MAX_EXTRACTED_CHARS = 120000
LOCAL_REVIEW_THRESHOLD = 35  # Points out of 100, *not* percent AI-written.
MIN_WORDS = 180

# These phrases are found in some ordinary human writing as well: evidence of
# style/repetition only; none is a signature of an AI system.
FORMULAIC_PHRASES = (
    'it is important to note that', 'in today\'s rapidly evolving',
    'in today\'s fast-paced', 'in conclusion', 'in summary',
    'moreover', 'furthermore', 'additionally', 'it is worth noting',
    'plays a crucial role', 'a multifaceted approach', 'delve into',
    'a testament to', 'in the realm of', 'the ever-evolving landscape',
    'this underscores the importance', 'ultimately',
)


def _zip_text(path: Path, prefix: str, suffix: str) -> str:
    # Limit compressed-package expansion: never blindly read unbounded XML.
    try:
        chunks = []
        expanded = 0
        with ZipFile(path) as package:
            entries = [x for x in package.infolist()
                       if x.filename.startswith(prefix) and x.filename.endswith(suffix)]
            if len(entries) > 180:
                raise ValueError('Too many document sections to review safely.')
            for entry in entries:
                if entry.file_size > 3_000_000 or expanded + entry.file_size > 8_000_000:
                    raise ValueError('Document text is too large for this local checker.')
                expanded += entry.file_size
                xml_data = package.read(entry)
                root = ET.fromstring(xml_data)
                tag = 't'
                # Only text nodes from Word/PowerPoint namespaces; ignored package metadata.
                words = [e.text for e in root.iter() if e.tag.rsplit('}', 1)[-1] == tag and e.text]
                chunks.append(' '.join(words))
        return '\n\n'.join(chunks)
    except (BadZipFile, ET.ParseError) as exc:
        raise ValueError('This Office file could not be read.') from exc


def extract_text(path: Path) -> str:
    """Extract visible text from supported formats; never run OCR or macros."""
    ext = path.suffix.lower()
    if ext not in LOCAL_EXTENSIONS:
        raise ValueError('Built-in review supports TXT, DOCX, PDF, and PPTX only.')
    if path.stat().st_size > MAX_REVIEW_BYTES:
        raise ValueError('Built-in review accepts files up to 6 MB.')
    if ext == '.txt':
        text = path.read_bytes().decode('utf-8-sig', errors='replace')
    elif ext == '.docx':
        text = _zip_text(path, 'word/document.xml', '.xml')
    elif ext == '.pptx':
        text = _zip_text(path, 'ppt/slides/slide', '.xml')
    else:
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError('PDF reading is unavailable. Install the pypdf dependency.') from exc
        try:
            reader = PdfReader(str(path), strict=False)
            if reader.is_encrypted:
                raise ValueError('Encrypted PDFs cannot be reviewed.')
            if len(reader.pages) > 50:
                raise ValueError('Only the first 50 pages are supported. Use a smaller file.')
            text = '\n\n'.join((page.extract_text() or '') for page in reader.pages)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError('Unable to extract text from this PDF.') from exc
    return re.sub(r'[^\S\n]+', ' ', text[:MAX_EXTRACTED_CHARS]).strip()


def analyze_text(text: str) -> dict:
    """Return explainable pattern flags, NOT AI probability or authorship judgment."""
    text = text[:MAX_EXTRACTED_CHARS]
    words = re.findall(r"\b[A-Za-z]+(?:['’-][A-Za-z]+)?\b", text)
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if len(s.split()) >= 5]
    paragraphs = [x.strip() for x in re.split(r'\n\s*\n', text) if len(x.split()) >= 10]
    base = {'status': 'READY', 'score': None, 'threshold': LOCAL_REVIEW_THRESHOLD,
            'word_count': len(words), 'sentence_count': len(sentences),
            'signals': [], 'method': 'local-writing-patterns-v1',
            'disclaimer': ('A writing-pattern score is not the percentage of AI-generated text. '
                           'Human and AI writing can share these patterns. Never use this result '
                           'alone to accuse, reject, or penalize a writer.')}
    if len(words) < MIN_WORDS or len(sentences) < 7:
        base.update(status='INSUFFICIENT', message=(
            f'Not enough readable prose for a meaningful style review. '
            f'At least {MIN_WORDS} words and 7 sentences are required.'))
        return base
    lower = text.lower()
    lowered_words = [w.lower() for w in words]
    signals = []

    def add(title: str, detail: str, points: int, excerpt: str = ''):
        signals.append({'title': title, 'detail': detail, 'points': points,
                        'excerpt': excerpt[:190]})

    phrase_counts = [(p, len(re.findall(r'(?<!\w)' + re.escape(p) + r'(?!\w)', lower)))
                     for p in FORMULAIC_PHRASES]
    abundant = [(p, n) for p, n in phrase_counts if n >= 2]
    # Multiple repeats can suggest overused transitions, not a model's identity.
    if sum(n for _, n in phrase_counts) >= 6 and len(abundant) >= 2:
        add('Repeated stock transitions',
            'Several generic linking phrases recur throughout the work.', 17,
            ', '.join(f'{p} ({n})' for p, n in abundant[:3]))
    elif sum(n for _, n in phrase_counts) >= 4:
        add('Frequent stock phrases',
            'Generic transitional wording occurs repeatedly; this is common in human essays too.', 8,
            ', '.join(f'{p} ({n})' for p, n in phrase_counts if n)[:190])

    # Repeated 4-word sequences are meaningful in prose only when beyond frequent stopwords.
    ngrams = Counter(tuple(lowered_words[i:i+4]) for i in range(len(lowered_words)-3))
    repetitive = [(k, n) for k, n in ngrams.most_common(15)
                  if n >= 4 and len(set(k)) >= 3]
    if repetitive:
        add('Repeated four-word wording', 'Several identical four-word sequences appear repeatedly.',
            min(19, 8 + 3 * len(repetitive)),
            '; '.join(f'"{" ".join(x)}" ×{n}' for x, n in repetitive[:3]))

    starters = [' '.join(re.findall(r"[A-Za-z']+", sentence.lower())[:3]) for sentence in sentences]
    starters = [s for s in starters if len(s.split()) == 3]
    top_starter, top_count = Counter(starters).most_common(1)[0] if starters else ('', 0)
    if len(starters) >= 10 and top_count / len(starters) >= .25 and top_count >= 4:
        add('Repeated sentence openings',
            'Many sentences begin with the same three words.', 16,
            f'"{top_starter}" starts {top_count} of {len(starters)} sentences')

    lengths = [len(re.findall(r'\b\w+\b', s)) for s in sentences]
    variation = pstdev(lengths) / max(mean(lengths), 1)
    if len(lengths) >= 12 and variation < .24:
        add('Very similar sentence lengths',
            'Sentence lengths are unusually regular. This may reflect editing, genre or style.', 12,
            f'Average {mean(lengths):.0f} words; variation ratio {variation:.2f}')

    if len(paragraphs) >= 5:
        sizes = [len(p.split()) for p in paragraphs]
        para_var = pstdev(sizes) / max(mean(sizes), 1)
        if para_var < .19:
            add('Uniform paragraph lengths',
                'Paragraphs are notably similar in length. Many templates produce this too.', 10,
                f'{len(paragraphs)} paragraphs; variation ratio {para_var:.2f}')

    # Long texts with low variation in content words may be formulaic or heavily constrained.
    if len(lowered_words) >= 350:
        lexical = len(set(lowered_words)) / len(lowered_words)
        if lexical < .31:
            add('Low word variety',
                'The same vocabulary occurs frequently throughout the text.', 9,
                f'{len(set(lowered_words))} unique words across {len(lowered_words)} words')

    score = min(100, sum(s['points'] for s in signals))
    base.update(status='REVIEW_SUGGESTED' if score >= LOCAL_REVIEW_THRESHOLD else 'NO_STRONG_FLAGS',
                score=score, signals=signals,
                message=('Some writing patterns are worth discussing with the author.'
                         if score >= LOCAL_REVIEW_THRESHOLD else
                         'No strong style flags found by these limited checks. This does not prove human authorship.'))
    base['passages'] = _flagged_passages(text, {item['title'] for item in signals})
    return base



def _flagged_passages(text: str, signal_titles: set[str]) -> list[dict]:
    """Quote actual passages that triggered observable writing-pattern checks.

    The excerpts are NOT identifications of machine-written text. Offsets are
    intentionally not treated as document editing coordinates across file types.
    """
    out: list[dict] = []
    seen: set[tuple[int, int]] = set()

    def append_match(start: int, end: int, reason: str, guidance: str) -> None:
        if len(out) >= 12 or (start, end) in seen:
            return
        seen.add((start, end))
        out.append({
            'before': text[max(0, start-95):start].strip(),
            'highlight': text[start:end].strip(),
            'after': text[end:min(len(text),end+95)].strip(),
            'reason': reason, 'guidance': guidance,
        })

    if {'Repeated stock transitions', 'Frequent stock phrases'} & signal_titles:
        for phrase in FORMULAIC_PHRASES:
            matches = list(re.finditer(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)', text, re.IGNORECASE))
            if len(matches) >= 2:
                for match in matches[:2]:
                    append_match(match.start(), match.end(), 'Repeated formulaic phrase',
                                 'Consider replacing or removing repeated transitions where they add little meaning.')
            if len(out) >= 7:
                break

    if 'Repeated four-word wording' in signal_titles and len(out) < 10:
        tokens = list(re.finditer(r"\b[A-Za-z]+(?:['’-][A-Za-z]+)?\b", text))
        keys = Counter(tuple(tok.group().lower() for tok in tokens[i:i+4])
                       for i in range(max(0,len(tokens)-3)))
        repeated = {key for key, count in keys.items() if count >= 4 and len(set(key)) >= 3}
        for i in range(max(0,len(tokens)-3)):
            key = tuple(tok.group().lower() for tok in tokens[i:i+4])
            if key in repeated:
                append_match(tokens[i].start(), tokens[i+3].end(), 'Repeated wording',
                             'Check whether this repeated four-word phrase is necessary or should be rephrased.')
                if len(out) >= 10:
                    break

    if 'Repeated sentence openings' in signal_titles and len(out) < 10:
        pieces = [x for x in re.finditer(r'[^.!?]+[.!?]?',text) if len(x.group().split()) >= 5]
        starters = []
        for piece in pieces:
            words = re.findall(r"[A-Za-z']+",piece.group().lower())
            starters.append(' '.join(words[:3]))
        if starters:
            most, count = Counter(starters).most_common(1)[0]
            if count >= 4:
                for piece, starter in zip(pieces,starters):
                    if starter == most:
                        fragment = re.search(r"[A-Za-z']+(?:\s+[A-Za-z']+){2}",piece.group())
                        if fragment:
                            append_match(piece.start()+fragment.start(),piece.start()+fragment.end(),
                                         'Repeated sentence opening',
                                         'Consider varying sentence openings only if it improves clarity.')
                    if len(out) >= 10:
                        break

    # Structural findings do not identify a specific suspect phrase. Instead
    # show an ordinary sample sentence and describe it honestly as a sample.
    if not out and (signal_titles & {'Very similar sentence lengths','Uniform paragraph lengths','Low word variety'}):
        sample = re.search(r'[^.!?\n]{35,220}[.!?]', text)
        if sample:
            append_match(sample.start(),sample.end(), 'Style sample (not an AI identification)',
                         'Review the document as a whole for clarity and appropriate variety; this passage alone proves nothing.')
    return out

def analyze_file(path: Path) -> dict:
    text = extract_text(path)
    result = analyze_text(text)
    result['sha256'] = sha256(path.read_bytes()).hexdigest()
    result['file_extension'] = path.suffix.lower()
    return result
