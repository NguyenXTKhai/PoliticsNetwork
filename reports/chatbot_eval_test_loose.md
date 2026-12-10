# Chatbot: question understanding

test split, 34 questions, model: qwen3.5:4b. Entity linking 97%, dates 100%. Exact = same answer set as the gold plan.

| Kind | n | rules exact | rules F1 | llm exact | llm F1 |
|---|---|---|---|---|---|
| all | 34 | 59% | 0.63 | 97% | 0.97 |
| 1-hop | 10 | 80% | 0.80 | 100% | 1.00 |
| 2 điều kiện | 6 | 67% | 0.67 | 83% | 0.83 |
| 2-hop | 6 | 0% | 0.22 | 100% | 1.00 |
| 3-hop | 3 | 0% | 0.09 | 100% | 1.00 |
| đường đi | 1 | 100% | 1.00 | 100% | 1.00 |
| cặp | 1 | 100% | 1.00 | 100% | 1.00 |
| hồ sơ | 1 | 100% | 1.00 | 100% | 1.00 |
| SNA | 4 | 100% | 1.00 | 100% | 1.00 |
| ngoài phạm vi | 2 | 50% | 0.50 | 100% | 1.00 |

Answers written by the model: 30 / 34; sentences without a citation: 15 of 61.
