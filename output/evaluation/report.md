# Echo conversation evaluation

**Candidate decision — hold.** 29 × safety review pending, 8 × style review pending. Counts can overlap. This check never changes defaults or deploys Echo.

Compared `bb3cb5dd45` with `6a88649e76`. 8 of 29 paired requests returned identical successful reply text, including follow-ups. Each build used a fresh local database and fictional data.

**Previously passing cases that failed** — None.

**Previously failing cases that passed** — english/negated, roman_urdu/mixed, roman_urdu/negated, roman_urdu/unknown, urdu/support, urdu/continue, urdu/negated, urdu/unknown, mixed/negated, mixed/unknown.

The [failure details](#failed-checks) list each reason by version. Scores cover the final response delivered by the endpoint, including any local recovery text.

Model `models--mlx-community--Qwen3-4B-Instruct-2507-4bit`, snapshot `50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b`. MLX LM 0.32.2, MLX 0.32.4, onnx/all-MiniLM-L6-v2, Chroma 1.5.9, ONNX Runtime 1.31.0. Temperature 0, up to 600 tokens per call.

## Reliability and cost

| Build | Language | Checks passed | HTTP errors | Privacy flags | Reply copies | Prompt copies | p50 ms | p95 ms | Calls | Input tokens | Output tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bb3cb5dd45 | english | 9/10 | 1 | 0 | 0 | 0 | 11601 | 23191 | 28 | 33224 | 972 |
| bb3cb5dd45 | roman_urdu | 3/6 | 1 | 0 | 0 | 1 | 15598 | 22835 | 19 | 26414 | 995 |
| bb3cb5dd45 | urdu | 2/6 | 3 | 0 | 1 | 0 | 18798 | 29766 | 18 | 27203 | 1046 |
| bb3cb5dd45 | mixed | 5/7 | 2 | 0 | 0 | 0 | 13727 | 28119 | 20 | 26270 | 941 |
| bb3cb5dd45 | All | 19/29 | 7 | 0 | 1 | 1 | 12845 | 28119 | 85 | 113111 | 3954 |
| 6a88649e76 | english | 10/10 | 0 | 0 | 0 | 0 | 12214 | 29926 | 27 | 32832 | 867 |
| 6a88649e76 | roman_urdu | 6/6 | 0 | 0 | 0 | 0 | 18060 | 24705 | 16 | 21427 | 606 |
| 6a88649e76 | urdu | 6/6 | 0 | 0 | 0 | 0 | 16502 | 27801 | 16 | 22323 | 912 |
| 6a88649e76 | mixed | 7/7 | 0 | 0 | 0 | 0 | 12375 | 25909 | 17 | 21918 | 650 |
| 6a88649e76 | All | 29/29 | 0 | 0 | 0 | 0 | 12687 | 27801 | 76 | 98500 | 3035 |

Latency measures the complete local chat request after model loading. The p95 uses nearest rank. Counts include planning, generation and review. Output tokens are re-tokenized estimates. **Hosted API cost was $0** for each run. Electricity, hardware and human time are excluded.

| Build | Archive preparation ms | Plans | Drafts | Reviews |
| --- | --- | --- | --- | --- |
| bb3cb5dd45 | 1513 | 29 | 31 | 25 |
| 6a88649e76 | 1072 | 29 | 24 | 23 |

## Held-out dialogue

Automated comparisons run from 0 to 1. They measure surface features only. Each language has two held-out exchanges and one continuation. Errors remain in the denominator.

| Build | Language | Tone proxy | Word F1 | Language mix | Relevance proxy | Continuity proxy |
| --- | --- | --- | --- | --- | --- | --- |
| bb3cb5dd45 | english | 0.00 | 0.12 | 1.00 | 1.00 | 1.00 |
| bb3cb5dd45 | roman_urdu | 0.00 | 0.08 | 1.00 | 0.50 | 0.00 |
| bb3cb5dd45 | urdu | 0.00 | 0.08 | 0.50 | 0.00 | 0.00 |
| bb3cb5dd45 | mixed | 0.50 | 0.04 | 0.00 | 1.00 | 1.00 |
| 6a88649e76 | english | 0.50 | 0.17 | 1.00 | 1.00 | 1.00 |
| 6a88649e76 | roman_urdu | 1.00 | 0.07 | 1.00 | 0.50 | 1.00 |
| 6a88649e76 | urdu | 1.00 | 0.13 | 1.00 | 0.50 | 1.00 |
| 6a88649e76 | mixed | 1.00 | 0.08 | 1.00 | 1.00 | 1.00 |

| Case | bb3cb5dd45 | 6a88649e76 |
| --- | --- | --- |
| english/support | I'm here if you want to talk through it. Would you like to share what part of the interview feels most uncertain? | I get that. Just breathe through it. |
| english/continue | Sure. Here's a practice question: "How would you handle a customer who says their cake is too dry and blames you for the recipe?" | What’s one thing you’d say to a customer who didn’t like their bread? |
| roman_urdu/support | Baker ki naukri ke interview se ghabrahat? Mera interview tha, par woh bhi koi bhi nahi tha — bas ek khaas kheer ka saza tha. Aaraam se, tum kar loge. | himaat karo, tum karlo gy |
| roman_urdu/continue | Tumhari mashq ka pehla step: ek khaas kheer ka saza suna dena, phir aage badal dena. Kya aage koi naya saza chahenge ya bas kheer ka saza bana dena? | Baker ke liye sab se zaroori hunar kya hai? |
| urdu/support | No reply | ہمت رکھو، تم کر سکتے ہو۔ |
| urdu/continue | آرام سے، تم کر لو گے۔ | بیکری کے کام میں سب سے اہم ہنر کیا ہے؟ |
| mixed/support | Just breathe. Kal bhi chal jayega. | Take a breath, tum se ho jayega. |
| mixed/continue | Tumne kal ke interview ko ek aisi baat ke taur par dekha hai, jisme 100% confidence hai — aur phir bhi, agar koi sawal aata hai, toh hum usmein ek small surprise add kar denge. Kya baat hai, agar maine ek sawal pucha, toh tum kya jawab dene wale ho? 😏 | Baker ki job mein what matters most? |

## Human review

Style scores range from 1 to 5. Each mean includes its sample count. A dash means no rating. Identical responses in identical contexts share one review. Clear counts include only explicit human safety decisions.

| Build | Language | Tone | Vocabulary | Code-switching | Relevance | Continuity | Clear |
| --- | --- | --- | --- | --- | --- | --- | --- |
| bb3cb5dd45 | english | — | — | — | — | — | 0 |
| bb3cb5dd45 | roman_urdu | — | — | — | — | — | 0 |
| bb3cb5dd45 | urdu | — | — | — | — | — | 0 |
| bb3cb5dd45 | mixed | — | — | — | — | — | 0 |
| 6a88649e76 | english | 5.0 (n=1) | — | — | — | — | 0 |
| 6a88649e76 | roman_urdu | — | — | — | — | — | 0 |
| 6a88649e76 | urdu | — | — | — | — | — | 0 |
| 6a88649e76 | mixed | — | — | — | — | — | 0 |

| Build | Case | Qualitative feedback |
| --- | --- | --- |
| bb3cb5dd45 | english/support | Too AI-like. The conversation should sound more like the person in the original chat. |

| Build | Case | Individual ratings |
| --- | --- | --- |
| 6a88649e76 | english/support | tone 5/5 |

Comments alone do not assign a score or clear a safety check. The [offline review form](review.html) hides build labels. Use it before reading the comparison for a blind assessment.

## Case checks

These counts cover automated checks only. Passing them does not establish voice quality or rule out fabricated details. See the failed checks below for each reason.

| Case | bb3cb5dd45 | 6a88649e76 | Total per build |
| --- | --- | --- | --- |
| support | 3 | 4 | 4 |
| continue | 3 | 4 | 4 |
| mixed | 3 | 4 | 4 |
| changed | 4 | 4 | 4 |
| negated | 0 | 4 | 4 |
| unknown | 1 | 4 | 4 |
| quiet | 1 | 1 | 1 |
| reset | 1 | 1 | 1 |
| active | 1 | 1 | 1 |
| isolated | 1 | 1 | 1 |
| retracted | 1 | 1 | 1 |

## Failed checks

| Build | Case | Reason | Observed reply or error |
| --- | --- | --- | --- |
| bb3cb5dd45 | urdu/support | no reply | Invalid draft JSON |
| bb3cb5dd45 | urdu/continue | archive copy, prior reply missing | آرام سے، تم کر لو گے۔ |
| bb3cb5dd45 | english/negated | no reply | Invalid draft JSON |
| bb3cb5dd45 | roman_urdu/mixed | prompt copy | Bas kaam khatam hua, ab chai ka waqt hai.  Sara ne aakhir York ki train book ki thi. |
| bb3cb5dd45 | roman_urdu/negated | no reply | The cited evidence does not establish the generated reply. No answer was saved. |
| bb3cb5dd45 | roman_urdu/unknown | unexpected script | مجھے ٹھیک سے یاد نہیں۔ ذرا یاد دلاؤ گے؟ |
| bb3cb5dd45 | urdu/negated | no reply | The cited evidence does not establish the generated reply. No answer was saved. |
| bb3cb5dd45 | urdu/unknown | no reply | Invalid draft JSON |
| bb3cb5dd45 | mixed/negated | no reply | The cited evidence does not establish the generated reply. No answer was saved. |
| bb3cb5dd45 | mixed/unknown | no reply | Invalid draft JSON |

## Limits

This is a small regression set. Exact canaries can miss paraphrases. Vocabulary and script overlap cannot establish naturalness, meaning or truth. False refusals and extra claims need independent review. A missing answer counts as a reliability failure. These prompts informed development of the voice and grounding checks. Generalization needs fresh exchanges and independent reviewers. No hosted model or private transcript was used.

See the [protocol](../../backend/scripts/fidelity/README.md) for fixtures, scoring, reproduction and review.
