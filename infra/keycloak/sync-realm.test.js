const assert = require("node:assert/strict");
const test = require("node:test");

const {
  buildRealmSettings,
  syncClientSettings,
  buildScopeGoogleIdentityProvider,
  buildWebClientSettings,
  normalizePublicOrigin,
  signInRealmSettings,
  adminCredentials,
} = require("./sync-realm.js");

const realmSeed = {
  displayName: "CHART",
  enabled: true,
  loginTheme: "chart",
  sslRequired: "external",
};

test("realm sync uses the deployment SSL mode", () => {
  assert.deepEqual(buildRealmSettings(realmSeed, "http://sandbox.chart.example"), {
    displayName: "CHART",
    enabled: true,
    loginTheme: "chart",
    sslRequired: "none",
  });
  assert.equal(
    buildRealmSettings(realmSeed, "https://sandbox.chart.example").sslRequired,
    "external",
  );
  assert.equal(buildRealmSettings(realmSeed).sslRequired, "external");
});

test("realm sync keeps a signed-in session for 30 days, active or not", () => {
  // CHART has no idle sign-out; Keycloak's session decides, so its defaults
  // (30 minutes idle, 10 hours in all) must not apply.
  assert.equal(signInRealmSettings.ssoSessionIdleTimeout, 30 * 24 * 60 * 60);
  assert.equal(signInRealmSettings.ssoSessionMaxLifespan, 30 * 24 * 60 * 60);
});

test("realm sync rejects an invalid SSL mode", () => {
  assert.throws(
    () => buildRealmSettings({ ...realmSeed, sslRequired: "sometimes" }),
    /sslRequired/,
  );
});

test("Google SSO stays untouched when credentials are not configured", () => {
  assert.equal(buildScopeGoogleIdentityProvider({}), null);
});

test("Google SSO requires the client credentials as a pair", () => {
  assert.throws(
    () =>
      buildScopeGoogleIdentityProvider({
        KEYCLOAK_GOOGLE_CLIENT_ID: "client-id",
      }),
    /Configure KEYCLOAK_GOOGLE_CLIENT_ID and KEYCLOAK_GOOGLE_CLIENT_SECRET together/,
  );
});

test("Google SSO restricts brokered identities to the Scope Impact domain", () => {
  const provider = buildScopeGoogleIdentityProvider({
    KEYCLOAK_GOOGLE_CLIENT_ID: "client-id",
    KEYCLOAK_GOOGLE_CLIENT_SECRET: "client-secret",
  });

  assert.equal(provider.alias, "scope-google");
  assert.equal(provider.providerId, "google");
  assert.equal(provider.trustEmail, true);
  assert.equal(provider.storeToken, false);
  assert.equal(provider.config.hostedDomain, "scopeimpact.fi");
  assert.equal(provider.config.defaultScope, "openid profile email");
});

test("Google SSO is disabled for an HTTP domain", () => {
  const provider = buildScopeGoogleIdentityProvider({
    CHART_WEB_ORIGIN: "http://sandbox.chart.example",
    KEYCLOAK_GOOGLE_CLIENT_ID: "client-id",
    KEYCLOAK_GOOGLE_CLIENT_SECRET: "client-secret",
  });

  assert.equal(provider.enabled, false);
});

test("Google SSO remains enabled for HTTPS and local HTTP", () => {
  const credentials = {
    KEYCLOAK_GOOGLE_CLIENT_ID: "client-id",
    KEYCLOAK_GOOGLE_CLIENT_SECRET: "client-secret",
  };

  assert.equal(
    buildScopeGoogleIdentityProvider({
      ...credentials,
      CHART_WEB_ORIGIN: "https://sandbox.chart.example",
    }).enabled,
    true,
  );
  assert.equal(
    buildScopeGoogleIdentityProvider({
      ...credentials,
      CHART_WEB_ORIGIN: "http://localhost:3100",
    }).enabled,
    true,
  );
});

test("web client settings use exact callback origins", () => {
  assert.deepEqual(buildWebClientSettings("https://chart.scopeimpact.fi"), {
    redirectUris: [
      "https://chart.scopeimpact.fi/auth/callback",
      "https://chart.scopeimpact.fi/auth/signin",
      "http://localhost:3100/auth/callback",
      "http://localhost:3100/auth/signin",
      "http://127.0.0.1:3100/auth/callback",
      "http://127.0.0.1:3100/auth/signin",
    ],
    webOrigins: [
      "https://chart.scopeimpact.fi",
      "http://localhost:3100",
      "http://127.0.0.1:3100",
    ],
    attributes: {
      "post.logout.redirect.uris":
        "https://chart.scopeimpact.fi##https://chart.scopeimpact.fi/*##" +
        "http://localhost:3100##http://localhost:3100/*##" +
        "http://127.0.0.1:3100##http://127.0.0.1:3100/*",
    },
  });
});

test("web client settings preserve an HTTP domain origin", () => {
  const settings = buildWebClientSettings("http://sandbox.chart.example");

  assert.equal(settings.redirectUris[0], "http://sandbox.chart.example/auth/callback");
  assert.equal(settings.webOrigins[0], "http://sandbox.chart.example");
});

test("public origin validation rejects IP fallbacks with paths or credentials", () => {
  assert.equal(
    normalizePublicOrigin("https://chart.scopeimpact.fi"),
    "https://chart.scopeimpact.fi",
  );
  assert.throws(
    () => normalizePublicOrigin("https://user@example.org/chart"),
    /CHART_WEB_ORIGIN/,
  );
});

test("syncClientSettings creates a client the realm does not have yet", async () => {
  // Regression: a renamed client shipped a realm export that could never be
  // applied, because the sync only ever updated an existing client. The deploy
  // failed and took the site down.
  const calls = [];
  const originalFetch = globalThis.fetch;
  let created = false;

  globalThis.fetch = async (url, init = {}) => {
    calls.push(`${init.method ?? "GET"} ${url}`);

    if (url.includes("clients?clientId=")) {
      const body = created ? [{ id: "new-id", clientId: "chart-core" }] : [];
      return { ok: true, status: 200, text: async () => JSON.stringify(body) };
    }
    if (init.method === "POST") {
      created = true;
      return { ok: true, status: 201, text: async () => "" };
    }
    return {
      ok: true,
      status: 200,
      text: async () => JSON.stringify({ id: "new-id", clientId: "chart-core" }),
    };
  };

  try {
    await syncClientSettings("token", [{ clientId: "chart-core", enabled: true }]);
  } finally {
    globalThis.fetch = originalFetch;
  }

  assert.ok(
    calls.some((c) => c.startsWith("POST") && c.endsWith("/clients")),
    `expected the client to be created, saw: ${calls.join(", ")}`,
  );
});

test("syncClientSettings applies the seed's flow switches to an existing client", async () => {
  // chart-web shipped with the password grant enabled; turning it off in the
  // seed must reach realms that already hold the client.
  const puts = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    if (init.method === "PUT") puts.push(JSON.parse(init.body));
    const body = url.includes("clients?clientId=")
      ? [{ id: "web-id", clientId: "chart-web" }]
      : { id: "web-id", clientId: "chart-web", directAccessGrantsEnabled: true };
    return { ok: true, status: 200, text: async () => JSON.stringify(body) };
  };

  try {
    await syncClientSettings("token", [
      { clientId: "chart-web", directAccessGrantsEnabled: false },
    ]);
  } finally {
    globalThis.fetch = originalFetch;
  }

  assert.equal(puts.length, 1);
  assert.equal(puts[0].directAccessGrantsEnabled, false);
});

test("a deployment must set Keycloak's operator credentials", () => {
  const deployed = "http://chart-keycloak:8080/identity";
  assert.throws(
    () => adminCredentials({}, deployed),
    /Set KEYCLOAK_ADMIN_USERNAME and KEYCLOAK_ADMIN_PASSWORD:/,
  );
  assert.throws(
    () => adminCredentials({ KEYCLOAK_ADMIN_USERNAME: "operator" }, deployed),
    /Set KEYCLOAK_ADMIN_PASSWORD:/,
  );
  // Keycloak on the same machine as a public CHART is still a deployment.
  assert.throws(
    () =>
      adminCredentials(
        { CHART_WEB_ORIGIN: "https://chart.example" },
        "http://127.0.0.1:8080",
      ),
    /Set KEYCLOAK_ADMIN_USERNAME and KEYCLOAK_ADMIN_PASSWORD:/,
  );
  assert.deepEqual(
    adminCredentials(
      { KEYCLOAK_ADMIN_USERNAME: "operator", KEYCLOAK_ADMIN_PASSWORD: "a-strong-one" },
      deployed,
    ),
    { username: "operator", password: "a-strong-one" },
  );
});

test("local development keeps the default operator credentials", () => {
  const local = { username: "admin", password: "admin" };
  assert.deepEqual(adminCredentials({}, "http://127.0.0.1:8080"), local);
  assert.deepEqual(
    adminCredentials(
      { CHART_WEB_ORIGIN: "http://localhost:3100" },
      "http://[::1]:8080",
    ),
    local,
  );
});
