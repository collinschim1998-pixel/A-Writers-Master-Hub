// Run with node test_simple_scanner.js. No browser or live data needed.
const fs=require('fs'), vm=require('vm'), assert=require('assert');
const s=fs.readFileSync(__dirname+'/assets/app.js','utf8');
const ctx=vm.createContext({});
vm.runInContext(s.slice(s.indexOf('const esc='),s.indexOf('\n',s.indexOf('const esc=')))+'\n'+s.slice(s.indexOf('function scanHeadline('),s.indexOf('function privateScannerPage('))+'\n'+s.slice(s.indexOf('function reviewSummaryHtml('),s.indexOf('function showBuiltInReport(')),ctx);
function html(report){ctx.report=report;return vm.runInContext('reviewSummaryHtml(report)',ctx)}
let h=html({status:'INSUFFICIENT',word_count:0,flagged_sentence_percent:0});assert(h.includes('Unable to scan'));assert(!h.includes('0%'));assert(!h.includes('word_count'));
h=html({status:'REVIEW_SUGGESTED',window_analysis:{status:'READY',generation_word_share:40,paraphrase_word_share:10,passages:[{text:'A <script> sentence.',category:'generation_review'}]}});assert(h.includes('50.0%'));assert(h.includes('A &lt;script&gt; sentence.'));assert(!h.includes('PDF report'));assert(!h.includes('Analysis details'));
h=html({status:'NO_STRONG_FLAGS',flagged_sentence_percent:0,window_analysis:{status:'NOT_CONFIGURED'}});assert(h.includes('AI model unavailable'));assert(!h.includes('AI screening estimate'));
assert(!s.includes('download-private-scan'));assert(!s.includes('download-local-report-pdf'));assert(s.includes('download-income-pdf'));
console.log('Simple scanner display tests passed.');
