import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agent


class ModeTests(unittest.TestCase):
    def test_legacy_aliases_and_fallback(self):
        self.assertEqual(agent.normalize_mode("quick"), "answer")
        self.assertEqual(agent.normalize_mode("detailed"), "explain")
        self.assertEqual(agent.normalize_mode("steps"), "steps")
        self.assertEqual(agent.normalize_mode("bogus"), "explain")

    def test_each_mode_has_distinct_format(self):
        answer = agent.build_instruction("answer", "2+2=?")
        explain = agent.build_instruction("explain", "2+2=?")
        steps = agent.build_instruction("steps", "2+2=?")
        self.assertIn("ONLY the final answer", answer)
        self.assertIn("✅ پاسخ:", explain)
        self.assertIn("step by step", steps)
        self.assertIn("⚠️", answer)  # uncertainty note even in answer-only
        self.assertIn("اطمینان", explain)


class DetectTests(unittest.TestCase):
    def test_multiple_choice_persian_and_latin(self):
        self.assertEqual(agent.detect_question_type(
            "کدام درست است؟\nالف) یک\nب) دو\nج) سه\nد) چهار"), "multiple_choice")
        self.assertEqual(agent.detect_question_type(
            "Which is correct?\na) one\nb) two\nc) three\nd) four"),
            "multiple_choice")

    def test_math_language_code_descriptive(self):
        self.assertEqual(agent.detect_question_type("مشتق x^2 چیست؟"), "math")
        self.assertEqual(agent.detect_question_type("معنی کلمهٔ کتاب چیست؟"),
                         "language")
        self.assertEqual(agent.detect_question_type(
            "خروجی برنامه چیست؟ print(2+2)"), "code")
        self.assertEqual(agent.detect_question_type(
            "علت جنگ جهانی اول را توضیح دهید"), "descriptive")
        self.assertEqual(agent.detect_question_type(""), "unknown")

    def test_type_guidance_reaches_prompt(self):
        instruction = agent.build_instruction(
            "explain", "الف) ۱\nب) ۲\nج) ۳\nد) ۴")
        self.assertIn("multiple-choice", instruction)

    def test_inline_options_with_hint_are_multiple_choice(self):
        self.assertEqual(agent.detect_question_type(
            "کدام گزینه درست است؟ الف) یک ب) دو ج) سه د) چهار"),
            "multiple_choice")
        self.assertEqual(agent.detect_question_type(
            "کدام گزینه صحیح است؟ 1) الف 2) ب"), "multiple_choice")
        self.assertEqual(agent.detect_question_type(
            "Which option is correct? a) one b) two"), "multiple_choice")

    def test_alef_option_is_counted(self):
        text = "\n".join(["الف) یک", "ب) دو", "ج) سه"])
        self.assertEqual(agent.detect_question_type(text), "multiple_choice")
        self.assertEqual(agent.detect_question_type(
            "کدام درست است؟\nالف)یک\nب)دو\nج)سه"), "multiple_choice")

    def test_false_positive_examples_from_debug_report(self):
        # «توان» inside «می‌توان», sin inside since, log inside biology,
        # dashes in state-of-the-art, and decimals must not look like math
        # or options.
        self.assertNotEqual(agent.detect_question_type(
            "چه می‌توان گفت درباره حافظ"), "math")
        self.assertNotEqual(agent.detect_question_type(
            "What causes inflation since 2020"), "math")
        self.assertNotEqual(agent.detect_question_type(
            "Explain biology"), "math")
        self.assertNotEqual(agent.detect_question_type(
            "state-of-the-art چیست"), "math")
        self.assertNotEqual(agent.detect_question_type(
            "جرم 2.5 کیلو با سرعت 3.5 و 1.5 متر"), "multiple_choice")
        # Real math still matches.
        self.assertEqual(agent.detect_question_type("2*3*4 = 24"), "math")
        self.assertEqual(agent.detect_question_type("توان دوم ۵ چیست"), "math")
        self.assertEqual(agent.detect_question_type("sin(x) چیست؟"), "math")


class TypeTagTests(unittest.TestCase):
    def test_labels_cover_the_five_chips(self):
        self.assertEqual(agent.type_label("multiple_choice"), "تستی")
        self.assertEqual(agent.type_label("math"), "ریاضی")
        self.assertEqual(agent.type_label("code"), "کد")
        self.assertEqual(agent.type_label("language"), "زبان")
        self.assertEqual(agent.type_label("descriptive"), "تشریحی")
        self.assertEqual(agent.type_label("unknown"), "")
        self.assertEqual(agent.type_label(None), "")

    def test_model_tag_is_extracted_and_removed(self):
        clean, kind = agent.split_type_tag(
            "✅ پاسخ: گزینهٔ ب\n\nچون ...\n[[type: multiple_choice]]")
        self.assertEqual(kind, "multiple_choice")
        self.assertEqual(clean, "✅ پاسخ: گزینهٔ ب\n\nچون ...")
        self.assertNotIn("[[type", clean)

    def test_persian_alias_and_unknown_tag(self):
        self.assertEqual(agent.split_type_tag("x\n[[type: ریاضی]]"),
                         ("x", "math"))
        self.assertEqual(agent.split_type_tag("x\n[[type: weird]]"),
                         ("x", None))
        self.assertEqual(agent.split_type_tag("just text"),
                         ("just text", None))

    def test_prompt_requests_machine_type_tag(self):
        payload = agent.build_request("explain", text="2+2")
        system = payload["systemInstruction"]["parts"][0]["text"]
        self.assertIn("[[type: KEY]]", system)
        self.assertIn("multiple_choice", system)

    def test_explicit_question_type_overrides_heuristic(self):
        instruction = agent.build_instruction(
            "explain", "Describe the graph", question_type="math")
        self.assertIn("math/physics/chemistry", instruction)


class DirectAnswerTests(unittest.TestCase):
    def test_extracts_direct_answer_line(self):
        self.assertEqual(
            agent.direct_answer("✅ پاسخ: گزینهٔ ب — ۲x\n\nتوضیح کامل"),
            "گزینهٔ ب — ۲x")
        self.assertEqual(
            agent.direct_answer("**پاسخ:** 4\n\nمراحل"), "4")
        self.assertEqual(agent.direct_answer("2x + 1"), "2x + 1")
        self.assertEqual(agent.direct_answer("-2"), "-2")
        self.assertEqual(agent.direct_answer("−۲"), "−۲")
        self.assertEqual(agent.direct_answer("\n\nاولین خط\nدوم"), "اولین خط")
        self.assertEqual(agent.direct_answer(""), "")

    def test_direct_answer_code_block_returns_code_not_language(self):
        self.assertEqual(
            agent.direct_answer("```python\nprint(2 + 2)\n```"),
            "print(2 + 2)")
        self.assertEqual(
            agent.direct_answer(
                "```python\nfor i in range(3):\n    print(i)\n```\n\nتوضیح"),
            "for i in range(3):\n    print(i)")
        # Unclosed block and language-less fence still return the code.
        self.assertEqual(
            agent.direct_answer("```\ndef f():\n    return 1"),
            "def f():\n    return 1")
        # Regular answers still return their first non-empty line.
        self.assertEqual(agent.direct_answer("x = 2 جواب است\n\nتوضیح"),
                         "x = 2 جواب است")


class RequestTests(unittest.TestCase):
    def test_request_shape_and_system(self):
        payload = agent.build_request("answer", text="2+2؟")
        self.assertIn("exam-answer agent",
                      payload["systemInstruction"]["parts"][0]["text"])
        self.assertEqual(payload["generationConfig"]["thinkingLevel"]
                         if "thinkingLevel" in payload["generationConfig"]
                         else payload["generationConfig"]["thinkingConfig"]
                         ["thinkingLevel"], "LOW")
        last = payload["contents"][-1]
        self.assertEqual(last["role"], "user")
        self.assertIn("Question: 2+2؟", last["parts"][0]["text"])

    def test_image_part(self):
        payload = agent.build_request("explain", image_png=b"png")
        parts = payload["contents"][-1]["parts"]
        self.assertIn("inline_data", parts[1])

    def test_follow_up_context_capped_and_ordered(self):
        context = [(f"q{i}", f"a{i}") for i in range(10)]
        payload = agent.build_request("explain", text="چرا؟", context=context)
        contents = payload["contents"]
        self.assertEqual(len(contents), agent.MAX_CONTEXT_TURNS * 2 + 1)
        self.assertEqual(contents[0]["parts"][0]["text"],
                         f"q{10 - agent.MAX_CONTEXT_TURNS}")
        self.assertEqual(contents[1]["role"], "model")
        self.assertIn("follow-up", contents[-1]["parts"][0]["text"])


if __name__ == "__main__":
    unittest.main()
