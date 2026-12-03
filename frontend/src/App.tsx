// Two views over one feed state: the watchlist at "/" (live) or "/?replay=<run_id>", and the redline
// at "/filings/<id>". The status bar stays on both so the replay banner never disappears.
import { Redline } from "./components/Redline";
import { StatusBar } from "./components/StatusBar";
import { Watchlist } from "./components/Watchlist";
import { etDate, etDateline, etTime } from "./lib/format";
import { useRoute } from "./lib/router";
import { useFeed } from "./lib/useFeed";
import { useFiling } from "./lib/useFiling";
import "./styles/app.css";

export function App() {
  const route = useRoute();
  const { state, flashDone } = useFeed(route.replayRunId);

  return (
    <>
      <StatusBar
        replay={state.replay}
        connection={state.connection}
        loaded={state.loaded}
        lastPollAt={state.lastPollAt}
        watchlist={state.watchlist}
        tickers={state.tickers}
        activeRunId={state.activeRunId}
        error={state.error}
        formatTime={etTime}
        dateline={etDateline(new Date())}
      />
      {route.filingId !== null ? (
        <FilingView id={route.filingId} replayRunId={route.replayRunId} />
      ) : (
        <Watchlist
          rows={state.loaded ? state.rows : []}
          companies={state.companies}
          flashIds={state.flashIds}
          onFlashEnd={flashDone}
          replayRunId={route.replayRunId}
          latestReplayRunId={state.latestReplayRunId}
          loaded={state.loaded}
        />
      )}
    </>
  );
}

function FilingView({ id, replayRunId }: { id: number; replayRunId: number | null }) {
  const load = useFiling(id);
  if (load.kind === "loading") return <p className="redline__none">LOADING…</p>;
  if (load.kind === "error") return <p className="redline__none">{load.message}</p>;
  const { filing, prior, redline } = load.detail;
  if (redline === null) {
    return (
      <p className="redline__none">
        {filing.ticker} · {filing.form} · {filing.status}
        {filing.status_reason !== null && ` · ${filing.status_reason}`} · NO REDLINE YET
      </p>
    );
  }
  return (
    <Redline
      filing={filing}
      redline={redline}
      priorFiledOn={prior?.accepted_at ?? null}
      replayRunId={replayRunId}
      formatDate={etDate}
    />
  );
}
