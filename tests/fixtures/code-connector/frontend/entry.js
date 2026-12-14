// Settings page of the ticket connector: stores the tracker token and tests the connection.
const { React, mui, api } = window.TurboEA.sdk;
const h = React.createElement;

function SettingsPage() {
  const [result, setResult] = React.useState(null);
  const test = () =>
    api
      .post("/ext/local-hello/test-connection", {})
      .then((res) => setResult(res.ok ? "Connected" : "Not connected"))
      .catch((err) => setResult(String(err)));
  return h(
    mui.Box,
    { sx: { p: 3 } },
    h(mui.Button, { variant: "contained", onClick: test }, "Test connection"),
    result && h(mui.Typography, { sx: { mt: 2 } }, result),
  );
}

window.TurboEA.register("local-hello", {
  key: "local-hello",
  routes: [
    {
      id: "settings",
      path: "/ext/local-hello/settings",
      label: "Ticket connector",
      icon: "sync",
      permission: "ext.local-hello.configure",
      component: SettingsPage,
    },
  ],
});
