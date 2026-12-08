"""Additional measurable style features; no untrained authorship percentages.
The nine-signal categories are inspired by George Kioko's DEV article supplied
by the user. Thresholds in that tutorial are not validated for academic writing.
"""
from collections import Counter
from statistics import mean,pstdev
import math,re
from statistical_ai import tokens, sentences, cv
PHRASES=('furthermore','moreover','additionally','consequently','nevertheless','nonetheless','in addition','as a result','delve into','delve deeper','explore the intricacies','navigate the complexities','shed light on','pave the way','it is worth noting','it bears mentioning','in today’s rapidly evolving','in the realm of','plays a crucial role','serves as a testament')
EXTRA_KEYS=('phrase_hits_per_1000','starter_repeat_share','opening_template_repeat_share','readability_grade','paragraph_mean_words','semicolon_colon_per_100','dash_per_100','sentence_length_autocorrelation','sentence_length_outlier_share')
FUNCTION_GROUPS={'the':'article','a':'article','an':'article','this':'demonstrative','that':'demonstrative','these':'demonstrative','those':'demonstrative','it':'pronoun','they':'pronoun','we':'pronoun','he':'pronoun','she':'pronoun','i':'pronoun','in':'preposition','on':'preposition','at':'preposition','for':'preposition','with':'preposition','by':'preposition','to':'preposition','of':'preposition','from':'preposition','however':'transition','moreover':'transition','furthermore':'transition','although':'conjunction','because':'conjunction','while':'conjunction','and':'conjunction','but':'conjunction','if':'conjunction'}
def category(w):
    if w in FUNCTION_GROUPS:return FUNCTION_GROUPS[w]
    for suffix in ('ing','tion','ment','ity','ly','ed','ous','ive','al'):
        if len(w)>len(suffix)+2 and w.endswith(suffix):return 'suffix:'+suffix
    return 'content'
def syllables(w):
    w=w.lower(); n=len(re.findall(r'[aeiouy]+',w))
    if w.endswith('e') and not w.endswith(('le','ee','ye')) and n>1:n-=1
    return max(1,n)
def repeated_share(items):
    c=Counter(items)
    return sum(v for v in c.values() if v>1)/len(items) if items else 0.0

def extra_features(text):
    w=tokens(text); s=sentences(text); n=len(w)
    if n<180 or len(s)<7:raise ValueError('At least 180 words and seven sentences required.')
    sw=[tokens(x) for x in s]; lengths=[len(x) for x in sw]; avg=mean(lengths)
    d=pstdev(lengths); a=[x-avg for x in lengths]; den=sum(x*x for x in a)
    ac=sum(x*y for x,y in zip(a,a[1:]))/den if den else 0
    norm=' '.join(w); hits=sum(len(re.findall(r'(?<!\w)'+re.escape(' '.join(tokens(p)))+r'(?!\w)',norm)) for p in PHRASES)
    paras=[len(tokens(x)) for x in re.split(r'\n\s*\n',text) if len(tokens(x))>=10]
    return dict(zip(EXTRA_KEYS,[1000*hits/n,repeated_share([x[0] for x in sw]),repeated_share([tuple(category(y) for y in x[:3]) for x in sw]),.39*n/len(s)+11.8*sum(map(syllables,w))/n-15.59,mean(paras) if paras else 0,100*len(re.findall(r'[;:]',text))/n,100*len(re.findall(r'[—–]',text))/n,ac,sum(abs(x-avg)>2*d for x in lengths)/len(s) if d else 0]))

def report_signals(text):
    try:f=extra_features(text)
    except ValueError:return {'status':'INSUFFICIENT'},[]
    msg=(f"Formulaic phrase hits per 1,000 words: {f['phrase_hits_per_1000']:.2f}; repeated first words: {100*f['starter_repeat_share']:.1f}%; repeated coarse opening templates: {100*f['opening_template_repeat_share']:.1f}%; approximate Flesch–Kincaid grade: {f['readability_grade']:.1f}. These can reflect academic conventions or language background.")
    msg2=(f"Mean paragraph length: {f['paragraph_mean_words']:.1f} words; colons/semicolons per 100 words: {f['semicolon_colon_per_100']:.2f}; dashes per 100 words: {f['dash_per_100']:.2f}; consecutive sentence length correlation: {f['sentence_length_autocorrelation']:.3f}; sentence length outliers: {100*f['sentence_length_outlier_share']:.1f}%. These describe structure, not authorship.")
    return {'status':'READY','metrics':{k:round(v,5) for k,v in f.items()}},[{'title':'Extended style and readability profile','detail':msg,'points':0,'excerpt':''},{'title':'Rhythm and punctuation profile','detail':msg2,'points':0,'excerpt':''}]
