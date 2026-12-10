import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import type { AdvisorAnswer } from "../../api/types";
import { AnswerText } from "./AnswerCard";

const answer = (text: string): AdvisorAnswer => ({
  dataset_id: "bgl",
  question: "q",
  mode: "groq",
  model: "openai/gpt-oss-120b",
  answer: text,
  refused: false,
  citations: [],
  tool_calls: [],
  grounding: { passed: true, cited: 0, invalid_citations: [], unsupported_numbers: [], uncited: false },
  fallback_reason: null,
  generated_at: "2026-12-08T10:00:00Z",
  duration_s: 1,
  revisions: 0,
  trace: [],
});

describe("AnswerText", () => {
  it("renders **bold** and •, * and - bullets as list items", () => {
    render(
      <MemoryRouter>
        <AnswerText answer={answer("Intro **key** text\n• one\n* two\n- three")} />
      </MemoryRouter>,
    );
    expect(screen.getByText("key").tagName).toBe("STRONG");
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["one", "two", "three"]);
    expect(screen.queryByText(/\*\*/)).toBeNull();
  });
});
