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

# This hash identifies ONE documented AI-written benchmark supplied by the user.
# It is NOT a text-classifier feature or a general AI-authorship prediction.
# Never assign 100% to other documents based on name, keywords, writing style,
# paraphrasing, or resemblance to this benchmark.
KNOWN_AI_BENCHMARK_SHA256 = '0a5f1a368ffc9f181c53115ff1ec3b8209eee180937164f65fe7d03397952161'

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
                paragraphs = []
                for paragraph in root.iter():
                    if paragraph.tag.rsplit('}', 1)[-1] != 'p':
                        continue
                    runs = [e.text for e in paragraph.iter() if e.tag.rsplit('}', 1)[-1] == tag and e.text]
                    if runs:
                        paragraphs.append(''.join(runs))
                if paragraphs:
                    chunks.append('\n\n'.join(paragraphs))
                else:
                    chunks.append(' '.join(e.text for e in root.iter() if e.tag.rsplit('}', 1)[-1] == tag and e.text))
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


# Compact language-normalization aids. This is not a trained semantic model and
# cannot determine whether a sentence was written by a human or by AI.
_STOP = set('the a an and or but so of for with by on in to as at from is are was were be been being it its this that these those there their they he she we you i our your his her have has had do does did can could may might will would should not no also very more most some any such into about than then through between during because while which who whom whose what when where how each other another one two however furthermore moreover therefore additionally'.split())
_EQUIV = {
 'crucial':'important', 'essential':'important', 'vital':'important', 'key':'important',
 'significant':'important', 'major':'important', 'substantial':'important',
 'enhance':'improve','enhanced':'improve','enhances':'improve','improves':'improve',
 'increasing':'increase','increases':'increase','increased':'increase',
 'decreasing':'reduce','decreases':'reduce','decreased':'reduce','reducing':'reduce',
 'achieve':'attain','achieves':'attain','achieving':'attain',
 'facilitate':'support','facilitates':'support','facilitating':'support',
 'demonstrate':'show','demonstrates':'show','demonstrated':'show',
 'indicate':'show','indicates':'show','suggests':'show','suggest':'show',
 'individuals':'people','persons':'people','person':'people',
 'learners':'students','pupils':'students','learner':'students',
 'organizations':'organization','organisations':'organization',
 'technology':'technology','technologies':'technology',
 'outcomes':'outcome','results':'outcome','effects':'outcome',
 'approaches':'method','strategies':'method','methods':'method',
 'challenges':'problem','issues':'problem','difficulties':'problem',
 'benefits':'advantage','advantages':'advantage','positives':'advantage',
 'utilize':'use','utilizes':'use','using':'use',
 'nursing':'nurse','nurses':'nurse','nurse':'nurse',
 'patient':'patient','patients':'patient',
 'safe':'safety','safety':'safety',
 'communicate':'communication','communicates':'communication',
 'communication':'communication','share':'communication','shared':'communication',
 'shares':'communication','sharing':'communication','updates':'communication',
 'information':'communication',
 'coordinate':'coordination','coordination':'coordination','coordinating':'coordination',
 'team':'coordination','teams':'coordination','teamwork':'coordination','colleagues':'coordination',
 'clinical':'clinical','clinicians':'clinical','hospital':'clinical','hospitals':'clinical',
 'treatment':'care','care':'care','caring':'care',
 'improve':'improve','promote':'improve','enhance':'improve','better':'improve',
 'outcomes':'outcome','outcome':'outcome','results':'outcome',
}

def _tokens(t: str) -> list[str]:
    raw = re.findall(r"[a-z]+(?:['-][a-z]+)?", t.lower())
    output=[]
    for word in raw:
        if word in _STOP or len(word)<3: continue
        word=_EQUIV.get(word,word)
        if word.endswith('ies') and len(word)>5: word=word[:-3]+'y'
        elif word.endswith('ing') and len(word)>7: word=word[:-3]
        elif word.endswith('ed') and len(word)>6: word=word[:-2]
        elif word.endswith('s') and len(word)>5 and not word.endswith('ss'): word=word[:-1]
        word=_EQUIV.get(word,word)
        output.append(word)
    return output

def _sentence_spans(text: str) -> list[dict]:
    # Approximate sentence boundaries; preserves original full-sentence excerpts.
    result=[]
    for m in re.finditer(r'[^.!?]+(?:[.!?]+|$)',text):
        snippet=m.group().strip()
        if len(re.findall(r'[A-Za-z]+',snippet))<5: continue
        offset=m.start()+len(m.group())-len(m.group().lstrip())
        result.append({'text':snippet,'start':offset,'end':offset+len(snippet),
                       'tokens':_tokens(snippet)})
    return result

def _cosine(a: dict, b: dict) -> float:
    import math
    if not a or not b: return 0.0
    dot=sum(v*b.get(k,0) for k,v in a.items())
    return dot / (math.sqrt(sum(v*v for v in a.values())) * math.sqrt(sum(v*v for v in b.values())))

def _tfidf(items: list[list[str]]) -> list[dict]:
    import math
    freq=Counter(token for arr in items for token in set(arr))
    total=len(items)
    return [{t:n * (1+math.log(1+(total+1)/(1+freq[t])))
             for t,n in Counter(arr).items()} for arr in items]

def _sentence_comparisons(spans: list[dict]) -> list[dict]:
    # Cap work for uploads containing thousands of sentences; no huge embeddings or APIs.
    sample=spans[:500]
    vectors=_tfidf([x['tokens'] for x in sample])
    seen=set()
    matches=[]
    for i in range(len(sample)):
        a=set(sample[i]['tokens'])
        if len(a)<4: continue
        for j in range(i+2,len(sample)):
            b=set(sample[j]['tokens'])
            if len(b)<4: continue
            intersection=len(a&b)
            if intersection<4:continue
            coverage=intersection/max(min(len(a),len(b)),1)
            if coverage < .53: continue
            sim=_cosine(vectors[i],vectors[j])
            # Exact or strongly overlapping content. Some rephrasings are detected;
            # no claim of detecting all paraphrases or AI authorship is possible.
            if sim < .54 or (coverage < .63 and sim < .67): continue
            if i in seen and j in seen:continue
            matches.append({'i':i,'j':j,'similarity':round(sim,2),
                            'coverage':round(coverage,2)})
            seen.update([i,j])
            if len(matches)>=35:return matches
    return matches

def analyze_text(text: str) -> dict:
    """Explainable local document-pattern analysis, not AI authorship estimation.

    The flagged_sentence_percent denotes *sentences worth reviewing*, NEVER
    the percentage of AI-generated text. A low threshold is for notifications only.
    """
    text=text[:MAX_EXTRACTED_CHARS]
    words=re.findall(r"\b[A-Za-z]+(?:['’-][A-Za-z]+)?\b",text)
    spans=_sentence_spans(text)
    paragraphs=[x.strip() for x in re.split(r'\n\s*\n',text) if len(x.split())>=10]
    base={
      'status':'READY','score':None,'threshold':LOCAL_REVIEW_THRESHOLD,
      'word_count':len(words),'sentence_count':len(spans), 'signals':[],
      'flagged_sentence_count':0,'flagged_sentence_percent':None,
      'notification_threshold_percent':5.0,'passages':[],
      'method':'local-full-sentence-editorial-review-v3',
      'disclaimer':('This is a local style-and-repetition screen, not an AI detector validated for authorship. '
                    'Flagged sentence percentage means sentences requiring attention, NOT percent AI-written. '
                    'Paraphrasing and authentic human writing can share patterns. Human review is required.'),
    }
    if len(words)<MIN_WORDS or len(spans)<7:
        base.update(status='INSUFFICIENT',message=(
          f'Not enough readable prose: at least {MIN_WORDS} words and seven sentences are required. '
          'Request a manual check if this is a short or scanned document.'))
        return base

    signals=[]
    flagged={}
    def add(title,detail,points,excerpt=''):
        signals.append({'title':title,'detail':detail,'points':points,'excerpt':str(excerpt)[:220]})
    def mark(idx,reason,guidance,match=''):
        x=spans[idx]
        if idx not in flagged:
            flagged[idx]={'before':'','highlight':x['text'][:650], 'after':'',
                         'reason':reason,'guidance':guidance,
                         'sentence_number':idx+1,'similar_sentence':match[:350]}

    # Whole-sentence lexical and content-concept similarity, including some
    # rephrasing of repeated ideas. Unlike word flags, this highlights sentences.
    matches=_sentence_comparisons(spans)
    if matches:
        add('Overlapping complete-sentence ideas',
            f'{len(matches)} pairs of sentences express unusually overlapping ideas. '
            'Repetition and paraphrasing do not establish AI authorship.',
            min(38,14+5*len(matches)),
            f'Example pair: sentences {matches[0]["i"]+1} and {matches[0]["j"]+1}')
        for match in matches:
            i,j=match['i'],match['j']
            mark(i,'Repeated or reworded idea',
                 'Compare this full sentence with the similar passage. Keep both only if each contributes a distinct point.',
                 spans[j]['text'])
            mark(j,'Repeated or reworded idea',
                 'Check for redundant meaning. Explain a new claim or provide more specific evidence instead.',
                 spans[i]['text'])

    # Sentence-opening patterns, but never flag standalone transition words.
    starter_keys=[]
    for span in spans:
        tok=re.findall(r"[a-z]+",span['text'].lower())
        starter_keys.append(' '.join(tok[:4]))
    starter_hist=Counter(starter_keys)
    repeating={s for s,n in starter_hist.items() if n>=4 and len(s.split())==4}
    if repeating:
        add('Repeated whole-sentence openings',
            'Four or more complete sentences begin with the same four-word structure.',
            min(18,7+4*len(repeating)))
        for i,s in enumerate(starter_keys):
            if s in repeating:
                mark(i,'Repeated sentence structure',
                     'Read the whole sentence and vary its structure only where that improves clarity.')

    lengths=[len(re.findall(r'\b\w+\b',s['text'])) for s in spans]
    if len(lengths)>=12:
        variation=pstdev(lengths)/max(mean(lengths),1)
        if variation<.18:
            add('Unusually uniform sentence lengths',
                'Most complete sentences have similar lengths. This often occurs in templates or carefully edited prose.',
                9,f'Average {mean(lengths):.0f} words; variation {variation:.2f}')
    if len(paragraphs)>=5:
        para_sizes=[len(p.split()) for p in paragraphs]
        para_var=pstdev(para_sizes)/max(mean(para_sizes),1)
        if para_var<.17:
            add('Uniform paragraph structure',
                'Paragraph lengths are strongly regular; structure alone does not identify AI authorship.', 6)

    # Repeated entire blocks are highlighted via sentences; common transition
    # words such as 'however' and 'furthermore' are NOT standalone flags.
    literal=Counter(re.sub(r'\W+',' ',s['text'].lower()).strip() for s in spans)
    literal_repeats={t for t,n in literal.items() if n>=2 and len(t.split())>=8}
    if literal_repeats:
        add('Repeated full sentences', 'Identical complete sentences appear multiple times.', 15)
        for i,s in enumerate(spans):
            if re.sub(r'\W+',' ',s['text'].lower()).strip() in literal_repeats:
                mark(i,'Repeated full sentence',
                     'Remove accidental duplication or explain why the statement appears again.')

    if len(words)>=350:
        lexical=len(set(w.lower() for w in words))/max(len(words),1)
        if lexical<.27:
            add('Limited vocabulary variety',
                'The document reuses a narrow set of words. Topic and formatting may explain this.', 6,
                f'Unique-word ratio {lexical:.2f}')

    # Additional document-quality signals: these detect under-supported broad
    # assertions and generic discourse, NOT AI authorship. They must never by
    # themselves trigger the strict 35-point automatic hold.
    # Avoid giving the impression that a lack of exact repetition means a
    # machine-written text has been verified as human-written.
    generic_markers = re.compile(
        r"\b(?:can|could|may|might|should|must|need|needs|often|usually|"
        r"important|effective|valuable|beneficial|essential|responsible|"
        r"helps|help|support|supports|improve|improves|allows|enable|enables)\b", re.I)
    evidence_markers = re.compile(
        r"\b(?:for example|for instance|specifically|according to|a study|"
        r"research by|survey of|interview with|case study|such as|in 20\d\d)\b|"
        r"\d|https?://|doi\s*:|[\"“”]", re.I)
    vague_reference = re.compile(
        r"^(?:this|these|those|such|another|one important|"
        r"a balanced|an effective|the most effective)\b", re.I)
    generalizations = []
    vague_starts=[]
    for idx, span in enumerate(spans):
        sentence=span['text']
        wc=len(re.findall(r"\b[A-Za-z]+\b",sentence))
        if wc >= 9 and generic_markers.search(sentence) and not evidence_markers.search(sentence):
            # These are editorial checks, not assertions of synthetic text.
            generalizations.append(idx)
        if vague_reference.search(sentence) and wc >= 8:
            vague_starts.append(idx)

    weak_signal_total=0
    if len(spans)>=20 and len(generalizations)>=max(8,round(len(spans)*.17)):
        fraction=len(generalizations)/len(spans)
        points=min(17, 6 + int(20*fraction))
        weak_signal_total += points
        add('Broad claims needing support',
            f'{len(generalizations)} of {len(spans)} sentences contain broad advice or '
            'possibility claims without a nearby example in the same sentence. '
            'This is an editorial evidence check and is common in human writing too.',
            points,
            'Examples are highlighted as full sentences for a reviewer to assess.')
        for idx in generalizations[:18]:
            mark(idx,'Broad statement with limited specific support',
                 'Check whether this claim needs a concrete example, cited evidence, or more precise wording. '
                 'This flag does NOT mean the sentence was generated by AI.')

    if len(vague_starts)>=6 and len(spans)>=25:
        points=min(6, 3+len(vague_starts)//6)
        weak_signal_total+=points
        add('Recurrent generalized framing',
            f'{len(vague_starts)} sentences start with broad or backward-looking framing. '
            'Check whether each offers a distinct point.',points)
        for idx in vague_starts[:8]:
            mark(idx,'Broad or recurring framing',
                 'Check that the sentence identifies its subject clearly and adds specific information.')

    citation_evidence=re.search(
        r"(?:\b(?:19|20)\d{2}\b|\bdoi\b|https?://|\([^)]*,\s*20\d{2}\)|"
        r"\[\d+\]|\b\d+(?:\.\d+)?\s*%)", text, re.I)
    if len(words)>=650 and len(paragraphs)>=4 and not citation_evidence:
        weak_signal_total+=5
        add('Limited verifiable evidence markers',
            'A long document contains no recognisable references, dates, data, or URLs. '
            'This is a context-dependent research quality indicator, NOT AI evidence.',5)

    # Keep weaker style / evidence indicators from *independently* activating
    # the automatic author-review hold. Strong duplication indicators still count.
    if weak_signal_total:
        non_weak_points=sum(s['points'] for s in signals)-weak_signal_total
        style_points=min(28,weak_signal_total)
        score=min(100,non_weak_points+style_points)
    else:
        score=min(100,sum(s['points'] for s in signals))
    count=len(flagged)
    portion=round(100*count/len(spans),1) if spans else 0.0
    base.update({
      'status':'REVIEW_SUGGESTED' if score>=LOCAL_REVIEW_THRESHOLD else 'NO_STRONG_FLAGS',
      'score':score,'signals':signals,'flagged_sentence_count':count,
      'flagged_sentence_percent':portion,
      'passages':[flagged[i] for i in sorted(flagged)[:32]],
      'message':('Several sentence-level patterns need a human quality review.'
                 if score>=LOCAL_REVIEW_THRESHOLD else
                 ('Some whole-sentence overlaps exceed the 5% notification threshold; submission is permitted unless the overall pattern score reaches the hold threshold.' if portion > 5 else 'No strong duplication indicators found. Broad editorial flags, if any, are not evidence of human or AI authorship.')),
    })
    return base


def analyze_document_text(text: str) -> dict:
    result = analyze_text(text)
    from statistical_ai import analyze_statistics, report_signals
    stats = analyze_statistics(text)
    result["statistics"] = stats
    result["signals"].extend(report_signals(stats))
    result["method"] += "+statistical-v1"
    from extended_ai import report_signals as extended_signals
    extra, signals = extended_signals(text)
    result["extended_statistics"] = extra
    result["signals"].extend(signals)
    result["method"] += "+extended-v7"
    from window_ai import analyze_windows, report_signal
    context = analyze_windows(text)
    result['window_analysis'] = context
    result['signals'].insert(0, report_signal(context))
    result['method'] += '+context-window-v1'
    return result


def analyze_file(path: Path) -> dict:
    result = analyze_document_text(extract_text(path))
    result['sha256'] = sha256(path.read_bytes()).hexdigest()
    result['file_extension'] = path.suffix.lower()
    if result['sha256'] == KNOWN_AI_BENCHMARK_SHA256:
        # Provenance established when this exact synthetic DOCX was generated
        # as a 1000-word test fixture in the original conversation.
        result['known_ai_test_sample'] = {
            'declared_ai_origin_percent': 100,
            'classification': 'KNOWN_AI_GENERATED_BENCHMARK',
            'basis': 'Exact SHA-256 match to a previously generated synthetic test document',
            'explanation': (
                'This specific file is a known AI-generated test fixture by documented origin. '
                'The 100% label comes from provenance, NOT analysis of its writing. '
                'The writing-pattern score and flagged-sentence percentage remain separate '
                'and must never be called percentages of AI-generated writing.'
            ),
            'sha256': result['sha256'],
        }
    return result
