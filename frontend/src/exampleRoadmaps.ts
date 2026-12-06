/** Static demo projects shown on the pre-sign-in landing page, so a visitor can actually click through
 * a roadmap and open real exercises before committing to anything -- not live output (that would cost
 * a real model call per visitor, with no signed-in identity to rate-limit against), fixed content
 * written once and shipped with the frontend.
 *
 * Only the first DEMO_FREE_EXERCISES items of each roadmap carry a `body` (the full exercise page);
 * the rest are summary-only on purpose -- clicking one of those is what the sign-in gate answers
 * instead of a page. */
export interface DemoExercise {
  title: string;
  summary: string;
  /** Markdown shown when this exercise is unlocked. Missing on purpose for a locked one -- its
   * absence is what `App.tsx` uses to know there is nothing to open yet. */
  body?: string;
}

export interface DemoRoadmap {
  objective: string;
  level: string;
  items: DemoExercise[];
}

export const DEMO_FREE_EXERCISES = 3;

/** A short plain-text taste of an exercise's body, for the roadmap list's hover preview -- stripped
 * of markdown syntax (code fences dropped entirely, not just unfenced) rather than shown raw, since
 * a hover preview is meant to be read at a glance, not rendered. */
export function previewText(body: string | undefined, max = 140): string {
  if (!body) return "";
  const plain = body
    .replace(/```[\s\S]*?```/g, "")
    .replace(/[#*_`>]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return plain.length > max ? `${plain.slice(0, max).trim()}…` : plain;
}

export const DEMO_ROADMAPS: DemoRoadmap[] = [
  {
    objective: "Build an AI agent with Python",
    level: "Beginner Python",
    items: [
      {
        title: "Wire up the model client",
        summary: "Call an LLM API and print its reply.",
        body:
          "Every agent starts the same way: one call to a model, one reply printed back.\n\n" +
          "```python\n" +
          "from openai import OpenAI\n\n" +
          "client = OpenAI()\n\n" +
          "response = client.chat.completions.create(\n" +
          '    model="gpt-4o-mini",\n' +
          '    messages=[{"role": "user", "content": "Say hello in one sentence."}],\n' +
          ")\n\n" +
          "print(response.choices[0].message.content)\n" +
          "```\n\n" +
          "Run it with:\n\n" +
          "```bash\n" +
          "pip install openai\n" +
          "export OPENAI_API_KEY=sk-...\n" +
          "python agent.py\n" +
          "```\n\n" +
          "**Your turn:** change the message to ask the model something about itself, and run it again.",
      },
      {
        title: "Hold a conversation",
        summary: "Keep message history so the model remembers earlier turns.",
        body:
          "A single call forgets everything the moment it answers. Keep a running list of messages " +
          "and append to it after every turn, so the model can refer back to what was already said.\n\n" +
          "```python\n" +
          'messages = [{"role": "system", "content": "You are a concise, helpful assistant."}]\n\n' +
          "while True:\n" +
          '    user_input = input("You: ")\n' +
          '    messages.append({"role": "user", "content": user_input})\n' +
          "    response = client.chat.completions.create(model=\"gpt-4o-mini\", messages=messages)\n" +
          "    reply = response.choices[0].message.content\n" +
          '    print("Agent:", reply)\n' +
          '    messages.append({"role": "assistant", "content": reply})\n' +
          "```\n\n" +
          "**Your turn:** ask it something, then ask a follow-up that only makes sense if it " +
          "remembers the first answer.",
      },
      {
        title: "Give it a tool",
        summary: "Let the model call a Python function instead of just talking.",
        body:
          "A tool is just a Python function the model can ask you to call. Describe it, run it when " +
          "asked, and feed the result back in.\n\n" +
          "```python\n" +
          "def get_weather(city: str) -> str:\n" +
          '    return f"It\'s sunny in {city}."  # a real version would call a weather API\n\n' +
          "tools = [{\n" +
          '    "type": "function",\n' +
          '    "function": {\n' +
          '        "name": "get_weather",\n' +
          '        "description": "Get the current weather for a city",\n' +
          '        "parameters": {\n' +
          '            "type": "object",\n' +
          '            "properties": {"city": {"type": "string"}},\n' +
          '            "required": ["city"],\n' +
          "        },\n" +
          "    },\n" +
          "}]\n\n" +
          "response = client.chat.completions.create(model=\"gpt-4o-mini\", messages=messages, tools=tools)\n" +
          "```\n\n" +
          "**Your turn:** read `response.choices[0].message.tool_calls`, call `get_weather` with the " +
          'arguments it gives you, and send the result back as a `"role": "tool"` message.',
      },
      {
        title: "Add memory",
        summary: "Keep facts across separate runs, not just within one conversation.",
      },
      {
        title: "Guard against bad tool calls",
        summary: "Validate what the model asks for before actually running it.",
      },
    ],
  },
  {
    objective: "Full-stack web app: JavaScript, AWS, CI/CD",
    level: "Beginner",
    items: [
      {
        title: "Build the API",
        summary: "A tiny Express server with one route.",
        body:
          "A full-stack app starts with something to call. A tiny Express server with one route is " +
          "enough to build everything else on top of.\n\n" +
          "```javascript\n" +
          'const express = require("express");\n' +
          "const app = express();\n\n" +
          'app.get("/api/hello", (req, res) => {\n' +
          '  res.json({ message: "Hello from the API" });\n' +
          "});\n\n" +
          'app.listen(3000, () => console.log("Listening on http://localhost:3000"));\n' +
          "```\n\n" +
          "Run it with:\n\n" +
          "```bash\n" +
          "npm init -y && npm install express\n" +
          "node server.js\n" +
          "```\n\n" +
          "**Your turn:** visit `http://localhost:3000/api/hello` in your browser and confirm you get " +
          "the JSON back.",
      },
      {
        title: "Serve the frontend",
        summary: "A plain HTML page that calls the API with fetch.",
        body:
          "Now give the API something to answer to. A plain HTML page with `fetch` is enough -- no " +
          "framework needed yet.\n\n" +
          "```html\n" +
          "<!doctype html>\n" +
          "<html>\n" +
          "  <body>\n" +
          '    <p id="out">Loading...</p>\n' +
          "    <script>\n" +
          '      fetch("http://localhost:3000/api/hello")\n' +
          "        .then((r) => r.json())\n" +
          '        .then((data) => (document.getElementById("out").textContent = data.message));\n' +
          "    </script>\n" +
          "  </body>\n" +
          "</html>\n" +
          "```\n\n" +
          '**Your turn:** open this file directly in your browser (no server needed for it yet) and ' +
          'confirm the text updates from "Loading..." to the API\'s message.',
      },
      {
        title: "Push it to AWS",
        summary: "Serve the frontend from an S3 static website bucket.",
        body:
          "Time to put the frontend somewhere real. An S3 bucket configured for static website " +
          "hosting is the simplest way to serve a plain HTML page to the internet.\n\n" +
          "```bash\n" +
          "aws s3 mb s3://your-unique-bucket-name\n" +
          "aws s3 website s3://your-unique-bucket-name --index-document index.html\n" +
          "aws s3 cp index.html s3://your-unique-bucket-name/index.html --acl public-read\n" +
          "```\n\n" +
          "**Your turn:** open the bucket's website endpoint URL in your browser (AWS shows it in " +
          "the bucket's Properties tab) and confirm your page loads from there instead of your own " +
          "machine.",
      },
      {
        title: "Automate the deploy",
        summary: "A GitHub Actions workflow runs the deploy on every push.",
      },
      {
        title: "Add the API behind it",
        summary: "Put the Express server behind API Gateway and Lambda so it's always on.",
      },
    ],
  },
];
