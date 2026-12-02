"""Integration tests with mocked neural scores. These do not measure classifier accuracy."""
import unittest, os
from unittest.mock import patch
from window_ai import analyze_windows
TEXT=' '.join(f'The project examined a range of different records and documented its findings carefully in section {i}.' for i in range(55))
class TestNeural(unittest.TestCase):
    def test_mixed_scores(self):
        with patch.dict(os.environ,{'AWH_NEURAL_MODEL_DIR':'/not-real','AWH_NEURAL_MODEL_REVISION':'a'*40,'AWH_NEURAL_REVIEW_THRESHOLD':'.95'}),patch('neural_ai.infer',side_effect=lambda d,t:[.99 if i==0 else .12 for i in range(len(t))]):
            r=analyze_windows(TEXT)
            self.assertEqual(r['status'],'READY');self.assertGreater(r['generation_word_share'],0);self.assertLess(r['generation_word_share'],100);self.assertIsNone(r['paraphrase_word_share']);self.assertTrue(all(x['category']=='generation_review' for x in r['passages']))
    def test_model_unavailable(self):
        with patch.dict(os.environ,{'AWH_NEURAL_MODEL_DIR':'/not-real','AWH_NEURAL_MODEL_REVISION':'a'*40}):
            r=analyze_windows(TEXT);self.assertEqual(r['status'],'UNAVAILABLE');self.assertNotIn('generation_word_share',r)
if __name__=='__main__':unittest.main()
