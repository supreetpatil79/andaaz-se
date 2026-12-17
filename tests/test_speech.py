from api import speech
from api.schema import Segment


def seg(i, s, e, text):
    return Segment(id=f"s{i}", interval_ms=(s, e), text=text, provider="test")


def test_segments_pad_join_and_overlap_long_regions():
    plan = speech.plan_segments([(1000, 2000), (2200, 2600), (10_000, 24_000)], 30_000)
    assert plan[0] == (700, 2900)  # padded and joined across a 200 ms gap
    long = [p for p in plan if p[0] >= 9000]
    assert all(e - s <= speech.MAX_SEG_MS for s, e in long)
    for (s1, e1), (s2, e2) in zip(long, long[1:]):
        assert e1 - s2 == speech.OVERLAP_MS  # windows overlap, not independent chunks
    assert long[0][0] == 9700 and long[-1][1] == 24_300


def test_segments_are_clamped_to_media_bounds():
    assert speech.plan_segments([(100, 29_900)], 30_000)[0][0] == 0
    assert speech.plan_segments([(100, 29_900)], 30_000)[-1][1] == 30_000


def test_punctuation_without_time_attaches_to_previous_word():
    assert speech.tokens("जब गाजर ऐसी हो जाए , तब दूध डालना ।") == ["जब", "गाजर", "ऐसी", "हो", "जाए,", "तब", "दूध", "डालना।"]


def test_overlap_merge_drops_repeated_tokens():
    a = seg(0, 0, 6000, "जब गाजर ऐसी हो जाए")
    b = seg(1, 4500, 9000, "हो जाए तब दूध डालना")
    assert [t.text for t in speech.merge([a, b])] == ["जब", "गाजर", "ऐसी", "हो", "जाए", "तब", "दूध", "डालना"]


def test_no_merge_without_time_overlap():
    a = seg(0, 0, 3000, "दूध डालो")
    b = seg(1, 5000, 8000, "दूध डालो")
    assert len(speech.merge([a, b])) == 4


def test_interpolated_words_stay_inside_their_segment():
    words = speech.interpolate(speech.merge([seg(0, 1000, 4000, "थोड़ा सा घी")]))
    assert [w.text for w in words] == ["थोड़ा", "सा", "घी"]
    assert words[0].start_ms == 1000 and words[-1].end_ms == 4000
    assert all(w.timing == "interpolated" and w.error_ms == 3000 for w in words)


def test_reference_words_survive_nukta_and_case():
    for w in ["थोड़ा", "थोडा", "ऐसी", "Aisi", "ITNA,"]:
        assert speech.norm(w) in speech.REFERENCE_WORDS, w


def test_utterances_split_on_pause_and_sentence_end():
    words = speech.interpolate(speech.merge([seg(0, 0, 2000, "घी डालो। बस इतना"), seg(1, 5000, 7000, "अब भूनो")]))
    utts = speech.utterances(words)
    assert [u.text for u in utts] == ["घी डालो।", "बस इतना", "अब भूनो"]
    assert len(utts[1].refs) == 1


class FakeTranscriber(speech.Transcriber):
    """The word is audible only where [word_start, word_end] lies fully inside the slice."""

    def __init__(self, word_start, word_end):
        self.ws, self.we = word_start, word_end

    def contains(self, start_ms, end_ms, word):
        return start_ms <= self.ws and self.we <= end_ms


def test_localise_narrows_to_the_slice_holding_the_word():
    found = FakeTranscriber(23_500, 23_900).localise("ऐसी", 22_000, 28_000)
    assert found and found[0] <= 23_500 and 23_900 <= found[1]
    assert found[1] - found[0] < 6000


def test_localise_reports_unconfirmed_when_no_slice_holds_the_word():
    # Word straddles the centre of a short parent: both halves still contain it -> overlap kept.
    found = FakeTranscriber(24_900, 25_100).localise("ऐसी", 22_000, 28_000)
    assert found and found[0] <= 24_900 and 25_100 <= found[1]


def test_differently_worded_overlap_is_not_interleaved():
    # Real failure: both overlapping pieces kept, words interleaved by time.
    a = seg(0, 0, 6000, "तो इसी स्टेज पर हम इसमें थोड़ा सा नमक और")
    b = seg(1, 4500, 10_500, "हम इसमें थोड़ा सा नमक ऐड करेंगे")
    words = [t.text for t in speech.merge([a, b])]
    assert words == ["तो", "इसी", "स्टेज", "पर", "हम", "इसमें", "थोड़ा", "सा", "नमक", "ऐड", "करेंगे"]


def test_unmatched_overlap_is_cut_at_the_middle_of_the_overlap():
    a = seg(0, 0, 6000, "एक दो तीन चार पांच छह")
    b = seg(1, 4500, 10_500, "सात आठ नौ दस ग्यारह बारह")
    words = [t.text for t in speech.merge([a, b])]
    assert len(words) < 12 and words[0] == "एक" and words[-1] == "बारह"
    assert len(words) == len(set(words))


def test_a_cook_who_never_pauses_long_is_split_at_clause_openers():
    # Two segments with a 600 ms pause: under the sentence pause, but "तो" opens a new instruction.
    words = speech.interpolate(speech.merge([seg(0, 0, 2000, "मैदा ऐड कर दें"), seg(1, 2600, 5000, "तो आप थोड़ा सा और डालें")]))
    assert [u.text for u in speech.utterances(words)] == ["मैदा ऐड कर दें", "तो आप थोड़ा सा और डालें"]


def test_a_short_pause_without_a_clause_opener_does_not_split():
    words = speech.interpolate(speech.merge([seg(0, 0, 2000, "थोड़ा सा"), seg(1, 2600, 5000, "और मैदा डाला है")]))
    assert [u.text for u in speech.utterances(words)] == ["थोड़ा सा और मैदा डाला है"]
