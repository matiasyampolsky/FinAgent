import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MarkdownMessage } from "@/components/MarkdownMessage";

describe("MarkdownMessage", () => {
  it("renders headings, bold, ordered/unordered lists, horizontal rules, and GFM tables", () => {
    const sample = [
      "### 2. 2026 Bowling Plus Charges",
      "",
      "Your 2026 spending at Bowling Plus totaled **1,224.60 ILS** across 10 visits:",
      "",
      "1. **2026-01-07:** 160.00 ILS",
      "2. **2026-02-01:** 141.30 ILS",
      "",
      "---",
      "",
      "- Active",
      "- Ended",
      "",
      "| Category | Amount |",
      "| --- | ---: |",
      "| Food | 1,975.20 ILS |",
    ].join("\n");

    const { container } = render(<MarkdownMessage content={sample} />);

    expect(
      screen.getByRole("heading", { level: 3, name: "2. 2026 Bowling Plus Charges" }),
    ).toBeInTheDocument();
    expect(screen.getByText("1,224.60 ILS").tagName).toBe("STRONG");
    expect(container.querySelector("ol")).not.toBeNull();
    expect(container.querySelector("ul")).not.toBeNull();
    expect(container.querySelectorAll("li").length).toBe(4);
    expect(container.querySelector("hr")).not.toBeNull();
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "1,975.20 ILS" })).toBeInTheDocument();
  });

  it("escapes raw HTML and prevents script/image XSS injection", () => {
    const malicious =
      'Safe text <script>alert(1)</script> and <img src="x" onerror="alert(1)" /> end.';
    const { container } = render(<MarkdownMessage content={malicious} />);

    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("<script>alert(1)</script>");
  });
});
