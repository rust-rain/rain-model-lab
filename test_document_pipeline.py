import unittest
from summarize_document import split_text, timestamp_at


class ChunkingTests(unittest.TestCase):
    def test_quote_starting_with_timestamp_gets_current_not_previous_stamp(self):
        source = '[00:10] earlier\n[01:23] current'
        self.assertEqual(timestamp_at(source, source.index('[01:23]')), '01:23')
        self.assertEqual(timestamp_at(source, source.index('current')), '01:23')

    def test_no_source_text_disappears_at_boundaries(self):
        for text in ['x' * 17001, ('alpha beta\n' * 1500), '  text\n' * 2000]:
            chunks = split_text(text, 5000)
            self.assertEqual(''.join(chunks), text)
            self.assertTrue(all(len(chunk) <= 5000 for chunk in chunks))


if __name__ == '__main__':
    unittest.main()
