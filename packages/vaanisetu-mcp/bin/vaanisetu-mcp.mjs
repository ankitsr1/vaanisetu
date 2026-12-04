#!/usr/bin/env node
import process from "node:process";

import {
  PACKAGE_NAME,
  PACKAGE_VERSION,
  VAANISETU_TOOLS,
  callTool,
  probeHealth,
  resolveApiUrl,
  runStdioServer,
} from "../src/server.mjs";

function printHelp() {
  const help = `${PACKAGE_NAME} v${PACKAGE_VERSION}
Zero-dependency Model Context Protocol (MCP) server for VaaniSetu S2S & Document AI.

Usage:
  vaanisetu-mcp              Run stdio JSON-RPC 2.0 MCP server
  vaanisetu-mcp --list-tools Print all MCP tools and JSON schemas
  vaanisetu-mcp --health     Probe GET $VAANISETU_API_URL/health
  vaanisetu-mcp --demo       Inspect tools and test hometown resolution
  vaanisetu-mcp --help       Show this help message

Environment:
  VAANISETU_API_URL  (default: http://127.0.0.1:8000)
  VAANISETU_API_KEY  (optional: sent as X-API-Key header)
`;
  process.stdout.write(help);
}

async function main() {
  const args = process.argv.slice(2);

  if (args.includes("--help") || args.includes("-h")) {
    printHelp();
    process.exit(0);
  }

  if (args.includes("--list-tools")) {
    process.stdout.write(
      JSON.stringify(
        {
          server: PACKAGE_NAME,
          version: PACKAGE_VERSION,
          api_url: resolveApiUrl(process.env),
          tools: VAANISETU_TOOLS,
        },
        null,
        2
      ) + "\n"
    );
    process.exit(0);
  }

  if (args.includes("--health")) {
    try {
      const status = await probeHealth(process.env);
      process.stdout.write(
        JSON.stringify({ ok: true, api_url: resolveApiUrl(process.env), status }, null, 2) +
          "\n"
      );
      process.exit(0);
    } catch (err) {
      process.stderr.write(
        JSON.stringify({
          ok: false,
          api_url: resolveApiUrl(process.env),
          error: err instanceof Error ? err.message : String(err),
        }) + "\n"
      );
      process.exit(1);
    }
  }

  if (args.includes("--demo")) {
    const apiUrl = resolveApiUrl(process.env);
    let backendSample;
    try {
      backendSample = await callTool(
        "vaanisetu_resolve_hometown",
        { query: "Varanasi", limit: 3 },
        process.env
      );
    } catch (err) {
      backendSample = {
        reachable: false,
        note: "Start local server with start_vc_demo.ps1 or uvicorn backend.api.ws_stream:app to run live inference.",
        error: err instanceof Error ? err.message : String(err),
      };
    }
    process.stdout.write(
      JSON.stringify(
        {
          server: PACKAGE_NAME,
          version: PACKAGE_VERSION,
          api_url: apiUrl,
          tool_names: VAANISETU_TOOLS.map((t) => t.name),
          hometown_demo: backendSample,
        },
        null,
        2
      ) + "\n"
    );
    process.exit(0);
  }

  await runStdioServer(process.env);
}

main().catch((err) => {
  process.stderr.write(
    `${PACKAGE_NAME} fatal error: ${err instanceof Error ? err.stack : String(err)}\n`
  );
  process.exit(1);
});
