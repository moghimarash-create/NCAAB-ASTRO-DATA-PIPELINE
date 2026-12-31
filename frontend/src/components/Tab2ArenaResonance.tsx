import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Compass, Globe2, Layers, Loader2, MapPin, Search, UserX, Users } from 'lucide-react';
import { api } from '../lib/api';
import { formatNum, safeArr, safeStr } from '../lib/format';
import type {
  ConcreteGematriaMode,
  GameMatrixResponse,
  GameRosterSide,
  NCAABTeamsReferenceResponse,
  Step0Config,
  TeamScope,
} from '../types/api';

interface Tab2ArenaResonanceProps {
  step0Config: Step0Config;
  availableSeasons: string[];
}

export const Tab2ArenaResonance: React.FC<Tab2ArenaResonanceProps> = ({
  step0Config,
  availableSeasons,
}) => {
  const [mode, setMode] = useState<ConcreteGematriaMode>(
    step0Config.activeModes?.[0] || 'TRICODE',
  );
  const [diffLayerView, setDiffLayerView] = useState<'DIFF' | 'HOME' | 'AWAY' | 'ALL_THREE'>('DIFF');
  const [seasonFilter, setSeasonFilter] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedGameId, setSelectedGameId] = useState('');

  const [matrixData, setMatrixData] = useState<GameMatrixResponse | null>(null);
  const [loadingMatrix, setLoadingMatrix] = useState(false);
  const [matrixErr, setMatrixErr] = useState<string | null>(null);

  const [teamsRef, setTeamsRef] = useState<NCAABTeamsReferenceResponse | null>(null);
  const [teamsScopeFilter, setTeamsScopeFilter] = useState<TeamScope>(
    step0Config.teamScope || 'KALSHI_D1_MAJOR',
  );
  const [teamTableSearch, setTeamTableSearch] = useState('');

  const loadTeamsRef = useCallback(async () => {
    try {
      const res = await api.getNcaabTeamsReference('FULL_D1_ALL');
      setTeamsRef(res);
    } catch {
      // ignore if offline
    }
  }, []);

  const loadGameMatrix = useCallback(async () => {
    setLoadingMatrix(true);
    setMatrixErr(null);
    try {
      const res = await api.getGameMatrix({
        mode,
        gameId: selectedGameId || undefined,
        search: searchQuery || undefined,
        season: seasonFilter || undefined,
      });
      setMatrixData(res);
    } catch (ex) {
      setMatrixErr(ex instanceof Error ? ex.message : String(ex));
      setMatrixData(null);
    } finally {
      setLoadingMatrix(false);
    }
  }, [mode, selectedGameId, searchQuery, seasonFilter]);

  useEffect(() => {
    void loadTeamsRef();
  }, [loadTeamsRef]);

  useEffect(() => {
    void loadGameMatrix();
  }, [loadGameMatrix]);

  const selectorGames = safeArr(matrixData?.selectorGames);
  const matrixRows = safeArr(matrixData?.matrix30);
  const homeRows = safeArr(matrixData?.homeMatrix30);
  const awayRows = safeArr(matrixData?.awayMatrix30);
  const diffRows = safeArr(matrixData?.diffMatrix30 ?? matrixData?.matrix30);
  const allD1Teams = safeArr(teamsRef?.teams);
  const neutralVenues = safeArr(teamsRef?.neutralVenues);
  const isDiff = Boolean(matrixData?.isDifferential);
  const isPlayerJ1 = matrixData?.gematriaMode === 'PLAYER_J1';
  const gameRoster = matrixData?.gameRoster ?? null;
  const hDegs = matrixData?.homeDegrees ?? matrixData?.degrees ?? [0, 0, 0];
  const aDegs = matrixData?.awayDegrees ?? [0, 0, 0];

  const filteredD1Teams = useMemo(() => {
    const q = teamTableSearch.trim().toLowerCase();
    return allD1Teams.filter((t) => {
      if (teamsScopeFilter === 'KALSHI_D1_MAJOR' && !t.is_kalshi_major) return false;
      if (!q) return true;
      return (
        t.tricode.toLowerCase().includes(q) ||
        t.full_name.toLowerCase().includes(q) ||
        t.conference.toLowerCase().includes(q) ||
        t.default_arena.toLowerCase().includes(q) ||
        t.city.toLowerCase().includes(q) ||
        t.state.toLowerCase().includes(q)
      );
    });
  }, [allD1Teams, teamsScopeFilter, teamTableSearch]);

  const renderRosterSideTable = (sideLabelFa: string, side: GameRosterSide, accentColor: string) => {
    const activePlayers = safeArr(side.activeTop12);
    const excludedPlayers = safeArr(side.excludedPlayers);
    const club = side.clubAnchor;
    return (
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: 10,
          padding: '12px 14px',
          background: 'var(--bg-inset)',
          border: '1px solid var(--border-strong)',
          borderRadius: 'var(--radius-md)',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Users size={16} style={{ color: accentColor }} />
            <strong style={{ color: accentColor, fontSize: '0.92rem' }}>
              {sideLabelFa}: {side.fullName} ({side.tricode})
            </strong>
            <span className="chip mono">
              {formatNum(side.activeCount)} بازیکن فعال (وزن ۱۲/۱۳ = {(side.rosterShareWeight * 100).toFixed(1)}%)
            </span>
          </div>
          <span className="chip mono" style={{ fontSize: '0.7rem' }}>
            منبع: {side.rosterSource}
          </span>
        </div>

        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>#</th>
                <th>نام بازیکن (ASCII)</th>
                <th>شماره خام → مؤثر</th>
                <th>جمتریا</th>
                <th>درجات فرمول J1 [53°, DEG2, DEG3]</th>
                <th>PreGame_MPG</th>
                <th>وزن w_i (۱۲/۱۳)</th>
                <th>کانال B / C / D</th>
                <th>Harmony / Power</th>
              </tr>
            </thead>
            <tbody>
              {activePlayers.map((p) => (
                <tr key={`${side.tricode}-${p.personId || p.playerName}-${p.rank}`}>
                  <td className="mono">{p.rank}</td>
                  <td>
                    <strong>{p.playerName}</strong>
                    {p.playerNameAscii !== p.playerName && (
                      <span className="mono" style={{ color: 'var(--text-muted)', marginInlineStart: 6, fontSize: '0.74rem' }}>
                        ({p.playerNameAscii})
                      </span>
                    )}
                  </td>
                  <td className="mono">
                    &quot;{p.rawJersey || '—'}&quot; → <strong style={{ color: 'var(--gold-400)' }}>{p.effectiveJersey}</strong>
                  </td>
                  <td className="mono">{p.nameGem}</td>
                  <td className="mono" style={{ color: 'var(--teal-400)', fontWeight: 700 }}>
                    [{p.deg1}°, {p.deg2}°, {p.deg3}°]
                  </td>
                  <td className="mono">
                    {p.pregameMpg.toFixed(2)}m{' '}
                    <span style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>({p.priorGamesUsed}g)</span>
                  </td>
                  <td className="mono">
                    {(p.weightWithin12 * 100).toFixed(1)}%{' '}
                    <span style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>
                      ({(p.weightIn12Plus1 * 100).toFixed(1)}%)
                    </span>
                  </td>
                  <td className="mono">
                    {p.channelBScore} / {p.channelCScore} / {p.channelDScore}
                  </td>
                  <td className="mono">
                    H={p.harmonyRatio.toFixed(2)} · P={p.astroPowerRaw.toFixed(1)}
                  </td>
                </tr>
              ))}
              {club && (
                <tr style={{ background: 'rgba(212, 175, 55, 0.08)' }}>
                  <td className="mono">+1</td>
                  <td>
                    <strong style={{ color: 'var(--gold-400)' }}>
                      هسته دانشگاه + سالن برگزاری + قطب افق ({club.mode} · {club.horizonPole} {club.horizonDeg}°)
                    </strong>
                  </td>
                  <td className="mono">Arena+{club.horizonPole}</td>
                  <td className="mono">—</td>
                  <td className="mono" style={{ color: 'var(--gold-400)', fontWeight: 700 }}>
                    [{club.degrees[0]}°, {club.degrees[1]}°, {club.degrees[2]}°]
                  </td>
                  <td className="mono">Anchor</td>
                  <td className="mono" style={{ color: 'var(--gold-400)', fontWeight: 700 }}>
                    1/13 ({(club.shareWeight * 100).toFixed(1)}%)
                  </td>
                  <td className="mono">
                    {club.channelBScore} / {club.channelCScore} / {club.channelDScore}
                  </td>
                  <td className="mono">P={club.astroPowerRaw.toFixed(1)}</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {excludedPlayers.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div className="field-label" style={{ fontSize: '0.75rem', color: 'var(--crimson-400)' }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <UserX size={13} />
                بازیکنان حذف‌شده پیش از مسابقه (OUT / INACTIVE / خارج از ۱۲ نفر برتر):
              </span>
            </div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {excludedPlayers.map((ex, idx) => (
                <span
                  key={`${side.tricode}-ex-${ex.personId || ex.playerName}-${idx}`}
                  className={`chip mono ${ex.reason.includes('OUT') || ex.reason.includes('INACTIVE') ? 'chip-crimson' : ''}`}
                  style={{ fontSize: '0.71rem' }}
                >
                  {ex.playerName} (#{ex.rawJersey || '—'}) · {ex.reason}
                  {ex.pregameMpg > 0 ? ` · ${ex.pregameMpg.toFixed(1)}m` : ''}
                </span>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  };

  const renderMatrixTable = (
    titleFa: string,
    rows: typeof matrixRows,
    colHeaders: [string, string, string],
    isDiffGrid = false,
  ) => (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {titleFa && (
        <div className="field-label" style={{ color: 'var(--gold-400)', fontWeight: 700 }}>
          <span>{titleFa}</span>
        </div>
      )}
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>#</th>
              <th>Planet</th>
              <th>Element / Pole</th>
              <th>Group</th>
              <th>{colHeaders[0]}</th>
              <th>{colHeaders[1]}</th>
              <th>{colHeaders[2]}</th>
              <th>{isDiffGrid ? 'Net Score (H−A)' : 'Row Score'}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((pRow) => (
              <tr key={pRow.planet}>
                <td>{pRow.planetIndex}</td>
                <td>
                  <strong>
                    {pRow.planetSymbol} {pRow.planet}
                  </strong>{' '}
                  <span style={{ color: 'var(--text-muted)' }}>({pRow.planetFa})</span>
                </td>
                <td>
                  {pRow.planetElement} ({pRow.planetPoleLabel})
                </td>
                <td>{pRow.group}</td>
                {pRow.cells.map((c) => (
                  <td
                    key={c.channel}
                    className={
                      !c.active
                        ? ''
                        : c.signedContribution > 0
                          ? 'cell-up'
                          : c.signedContribution < 0
                            ? 'cell-down'
                            : ''
                    }
                  >
                    {c.active
                      ? isDiffGrid || isPlayerJ1
                        ? `${c.aspectName} → ${c.signedContribution > 0 ? '+' : ''}${c.signedContribution}`
                        : `${c.symbol} ${c.aspectName} [${c.interaction} · w=${c.weight}] (${c.signedContribution > 0 ? '+' : ''}${c.signedContribution})`
                      : '—'}
                  </td>
                ))}
                <td className={pRow.rowSignedScore > 0 ? 'cell-up' : pRow.rowSignedScore < 0 ? 'cell-down' : ''}>
                  {pRow.rowSignedScore > 0 ? '+' : ''}
                  {pRow.rowSignedScore}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      {/* Panel 1: 30-Cell NCAAB Game Matrix, ASC/MC & Local Arena Planetary Hour Inspector */}
      <section className="panel">
        <div className="panel-header">
          <div className="panel-title-group">
            <h2 className="panel-title">
              <Layers size={18} style={{ color: 'var(--gold-400)' }} />
              <span>بازرس شفاف ماتریس ۳۰ سلولی (۱۰ سیاره × کانال‌های B/C/D)، راستر ۱۲+۱ بازیکنان (PLAYER_J1) و افق واقعی سالن مسابقه</span>
            </h2>
            <p className="panel-desc">
              بررسی دقیق هر مسابقه بسکتبال دانشگاهی با کلید یکتای Game_ID، مختصات بدون NULL سالن یا زمین بی‌طرف (Is_Neutral_Site)، درجات J1 بازیکنان و وزن PreGame_MPG بدون نشت داده
            </p>
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <button
              id="btn-matrix-mode-TRICODE"
              type="button"
              className={`preset-pill ${mode === 'TRICODE' ? 'selected' : ''}`}
              onClick={() => setMode('TRICODE')}
            >
              TRICODE
            </button>
            <button
              id="btn-matrix-mode-FULL_NAME"
              type="button"
              className={`preset-pill ${mode === 'FULL_NAME' ? 'selected' : ''}`}
              onClick={() => setMode('FULL_NAME')}
            >
              FULL_NAME
            </button>
            <button
              id="btn-matrix-mode-SCENARIO_B"
              type="button"
              className={`preset-pill ${mode === 'SCENARIO_B' ? 'selected' : ''}`}
              onClick={() => setMode('SCENARIO_B')}
            >
              SCENARIO_B (تفاضلی سالن)
            </button>
            <button
              id="btn-matrix-mode-SCENARIO_C"
              type="button"
              className={`preset-pill ${mode === 'SCENARIO_C' ? 'selected' : ''}`}
              onClick={() => setMode('SCENARIO_C')}
            >
              SCENARIO_C (تفاضلی ASC/DSC)
            </button>
            <button
              id="btn-matrix-mode-PLAYER_J1"
              type="button"
              className={`preset-pill ${mode === 'PLAYER_J1' ? 'selected' : ''}`}
              onClick={() => setMode('PLAYER_J1')}
            >
              PLAYER_J1 (بازیکن‌محور ۱۲+۱)
            </button>
          </div>
        </div>

        <div className="panel-body" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="form-grid">
            <div className="field">
              <label className="field-label" htmlFor="select-matrix-season">
                فیلتر فصل دانشگاهی
              </label>
              <select
                id="select-matrix-season"
                className="select mono"
                value={seasonFilter}
                onChange={(e) => {
                  setSeasonFilter(e.target.value);
                  setSelectedGameId('');
                }}
              >
                <option value="">همه فصل‌ها</option>
                {availableSeasons.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label className="field-label" htmlFor="input-matrix-game-search">
                جستجوی دانشگاه / سالن / شهر بی‌طرف (مثلاً DUKE، UNC، Las Vegas، Bahamas)
              </label>
              <div style={{ position: 'relative' }}>
                <input
                  id="input-matrix-game-search"
                  type="text"
                  className="input mono"
                  style={{ paddingInlineStart: 30 }}
                  placeholder="DUKE @ UNC / Cameron Indoor / Madison Square Garden..."
                  value={searchQuery}
                  onChange={(e) => {
                    setSearchQuery(e.target.value);
                    setSelectedGameId('');
                  }}
                />
                <Search size={14} style={{ position: 'absolute', left: 10, top: 10, color: 'var(--text-muted)' }} />
              </div>
            </div>

            <div className="field">
              <label className="field-label" htmlFor="select-matrix-game-id">
                <span>انتخاب مسابقه ({formatNum(matrixData?.matchingGamesTotal ?? 0)} مورد)</span>
              </label>
              <select
                id="select-matrix-game-id"
                className="select mono"
                value={matrixData?.gameId || selectedGameId}
                onChange={(e) => setSelectedGameId(e.target.value)}
              >
                {selectorGames.map((g) => (
                  <option key={g.gameId} value={g.gameId}>
                    {g.gameDateEt} · {g.matchup} ({g.scoreLabel}){g.isNeutral ? ' [NEUTRAL]' : ''} [{g.gameId}]
                  </option>
                ))}
              </select>
            </div>
          </div>

          {loadingMatrix ? (
            <div style={{ padding: 28, textAlign: 'center', color: 'var(--text-secondary)' }}>
              <Loader2 size={20} className="spin" style={{ verticalAlign: 'middle', marginInlineEnd: 8 }} />
              در حال بارگذاری ماتریس ۳۰ سلولی مسابقه...
            </div>
          ) : matrixErr ? (
            <div className="banner banner-gold">{matrixErr}</div>
          ) : matrixData ? (
            <>
              <div className="kpi-strip" style={{ borderRadius: 'var(--radius-md)', overflow: 'hidden', border: '1px solid var(--border-hairline)' }}>
                <div className="kpi-cell">
                  <span className="kpi-label">مسابقه و Game_ID یکتا</span>
                  <span className="kpi-value mono">
                    {matrixData.matchup} · {matrixData.gameId}
                  </span>
                </div>
                <div className="kpi-cell">
                  <span className="kpi-label">سالن برگزاری / پرچم Is_Neutral_Site</span>
                  <span className="kpi-value" style={{ fontSize: '0.86rem' }}>
                    {matrixData.arenaName} ({matrixData.arenaCity}) {matrixData.isNeutral ? '· [Is_Neutral_Site=1]' : '· [Home=0]'}
                  </span>
                </div>
                <div className="kpi-cell">
                  <span className="kpi-label">مختصات بدون NULL و وقت محلی</span>
                  <span className="kpi-value mono" style={{ fontSize: '0.82rem' }}>
                    {matrixData.arenaLat.toFixed(4)}, {matrixData.arenaLon.toFixed(4)} · {matrixData.startTimeLocal}
                  </span>
                </div>
                <div className="kpi-cell">
                  <span className="kpi-label">طالع ASC / غارب DSC / MC / Retro</span>
                  <span className="kpi-value mono" style={{ color: 'var(--teal-400)' }}>
                    ASC {matrixData.ascDeg}° · DSC {safeStr(matrixData.dscDeg, String(((matrixData.ascDeg + 180) % 360).toFixed(2)))}° · MC {matrixData.mcDeg}° · R={matrixData.retroCount}
                  </span>
                </div>
                <div className="kpi-cell">
                  <span className="kpi-label">حاکم روز و ساعت سیاره‌ای سالن</span>
                  <span className="kpi-value mono" style={{ color: 'var(--gold-400)' }}>
                    Day: {matrixData.dayRuler} · Hour #{matrixData.hourIndex + 1}: {matrixData.hourRuler}
                  </span>
                </div>
                <div className="kpi-cell">
                  <span className="kpi-label">
                    {isPlayerJ1
                      ? 'هسته +1 دانشگاه (SCENARIO_C · ۱/۱۳) + راستر ۱۲ نفره'
                      : isDiff
                        ? `۶ درجه میزبان و میهمان (${matrixData.gematriaMode})`
                        : `درجات DEG1 / DEG2 / DEG3 (${matrixData.gematriaMode})`}
                  </span>
                  <span className="kpi-value mono" style={{ fontSize: isDiff ? '0.78rem' : undefined }}>
                    {isDiff
                      ? `H:[${hDegs[0]}°, ${hDegs[1]}°, ${hDegs[2]}°] · A:[${aDegs[0]}°, ${aDegs[1]}°, ${aDegs[2]}°]`
                      : `${matrixData.degrees[0]}° / ${matrixData.degrees[1]}° / ${matrixData.degrees[2]}° (Spread: ${matrixData.spreadCvsB})`}
                  </span>
                </div>
              </div>

              {isPlayerJ1 && gameRoster && (
                <div
                  id="panel-player-j1-roster-inspector"
                  style={{ display: 'flex', flexDirection: 'column', gap: 12 }}
                >
                  <div className="banner banner-emerald" style={{ padding: '9px 14px' }}>
                    <span>
                      <strong>بازرس راستر ۱۲+۱ حالت PLAYER_J1:</strong> فرمول درجات هر بازیکن{' '}
                      <span className="mono">[53°, Name%360, (Name+EffJersey)%360]</span> با نگاشت{' '}
                      <span className="mono">&quot;0&quot;→10</span> و <span className="mono">&quot;00&quot;→20</span>، وزن‌دهی{' '}
                      <span className="mono">PreGame_MPG</span> با شرط اکید صفر نشت داده (<span className="mono">&lt; {matrixData.gameDateEt}</span>) و ترکیب{' '}
                      <span className="mono">12/13 Roster + 1/13 SCENARIO_C</span>
                    </span>
                  </div>
                  {renderRosterSideTable('راستر ۱۲+۱ میزبان (Home)', gameRoster.home, 'var(--emerald-400)')}
                  {renderRosterSideTable('راستر ۱۲+۱ میهمان (Away)', gameRoster.away, 'var(--gold-400)')}
                </div>
              )}

              {isDiff && (
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: 10,
                    flexWrap: 'wrap',
                    padding: '10px 14px',
                    background: 'var(--bg-inset)',
                    border: '1px solid var(--border-strong)',
                    borderRadius: 'var(--radius-md)',
                  }}
                >
                  <div className="mono" style={{ fontSize: '0.8rem', display: 'flex', gap: 14, flexWrap: 'wrap' }}>
                    <span style={{ color: 'var(--emerald-400)' }}>
                      میزبان ({matrixData.homeTricode}): B={matrixData.homeChannelScores?.B ?? 0}, C={matrixData.homeChannelScores?.C ?? 0}, D={matrixData.homeChannelScores?.D ?? 0}
                    </span>
                    <span style={{ color: 'var(--crimson-400)' }}>
                      میهمان ({matrixData.awayTricode}): B={matrixData.awayChannelScores?.B ?? 0}, C={matrixData.awayChannelScores?.C ?? 0}, D={matrixData.awayChannelScores?.D ?? 0}
                    </span>
                    <span style={{ color: 'var(--gold-400)', fontWeight: 700 }}>
                      تفاضل خالص (Home−Away): B={matrixData.channelBScore}, C={matrixData.channelCScore}, D={matrixData.channelDScore} (Spread={matrixData.spreadCvsB})
                    </span>
                  </div>

                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <button
                      id="btn-diff-layer-DIFF"
                      type="button"
                      className={`preset-pill ${diffLayerView === 'DIFF' ? 'selected' : ''}`}
                      onClick={() => setDiffLayerView('DIFF')}
                    >
                      ماتریس تفاضلی (Home − Away)
                    </button>
                    <button
                      id="btn-diff-layer-HOME"
                      type="button"
                      className={`preset-pill ${diffLayerView === 'HOME' ? 'selected' : ''}`}
                      onClick={() => setDiffLayerView('HOME')}
                    >
                      ماتریس میزبان ({matrixData.homeTricode})
                    </button>
                    <button
                      id="btn-diff-layer-AWAY"
                      type="button"
                      className={`preset-pill ${diffLayerView === 'AWAY' ? 'selected' : ''}`}
                      onClick={() => setDiffLayerView('AWAY')}
                    >
                      ماتریس میهمان ({matrixData.awayTricode})
                    </button>
                    <button
                      id="btn-diff-layer-ALL_THREE"
                      type="button"
                      className={`preset-pill ${diffLayerView === 'ALL_THREE' ? 'selected' : ''}`}
                      onClick={() => setDiffLayerView('ALL_THREE')}
                    >
                      نمایش هم‌زمان هر ۳ ماتریس
                    </button>
                  </div>
                </div>
              )}

              {!isDiff ? (
                renderMatrixTable(
                  '',
                  matrixRows,
                  [
                    `Channel B · Home (${matrixData.homeTricode} · DEG1=${matrixData.degrees[0]}°)`,
                    `Channel C · Away (${matrixData.awayTricode} · DEG2=${matrixData.degrees[1]}°)`,
                    `Channel D · Combined (DEG3=${matrixData.degrees[2]}°)`,
                  ],
                  false,
                )
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                  {(diffLayerView === 'DIFF' || diffLayerView === 'ALL_THREE') &&
                    renderMatrixTable(
                      `۱. ماتریس تفاضلی خالص ۳۰ سلولی (Home − Away · ${matrixData.gematriaMode})`,
                      diffRows,
                      isPlayerJ1
                        ? [
                            'Net B · Anchor 53° (12+1 Home − Away)',
                            'Net C · Player Name%360 (12+1 Home − Away)',
                            'Net D · (Name+EffJersey)%360 + ASC/DSC (12+1)',
                          ]
                        : [
                            `Net B · Tricode (H:${hDegs[0]}° − A:${aDegs[0]}°)`,
                            `Net C · Full Name (H:${hDegs[1]}° − A:${aDegs[1]}°)`,
                            matrixData.gematriaMode === 'SCENARIO_C'
                              ? `Net D · Arena + ASC/DSC (H:${hDegs[2]}° − A:${aDegs[2]}°)`
                              : `Net D · Tricode + Arena (H:${hDegs[2]}° − A:${aDegs[2]}°)`,
                          ],
                      true,
                    )}

                  {(diffLayerView === 'HOME' || diffLayerView === 'ALL_THREE') &&
                    renderMatrixTable(
                      `۲. ماتریس ۳۰ سلولی میزبان (${matrixData.homeFullName} · ${matrixData.homeTricode})`,
                      homeRows,
                      isPlayerJ1
                        ? [
                            'B_Home · 12/13 (53°) + 1/13 Club',
                            'C_Home · 12/13 (Name%360) + 1/13 Club',
                            'D_Home · 12/13 (Name+EffJersey) + 1/13 ASC',
                          ]
                        : [
                            `B_Home · ${matrixData.homeTricode} (${hDegs[0]}°)`,
                            `C_Home · ${matrixData.homeFullName} (${hDegs[1]}°)`,
                            matrixData.gematriaMode === 'SCENARIO_C'
                              ? `D_Home · Arena + ASC (${hDegs[2]}°)`
                              : `D_Home · ${matrixData.homeTricode} + Arena (${hDegs[2]}°)`,
                          ],
                      false,
                    )}

                  {(diffLayerView === 'AWAY' || diffLayerView === 'ALL_THREE') &&
                    renderMatrixTable(
                      `۳. ماتریس ۳۰ سلولی میهمان (${matrixData.awayFullName} · ${matrixData.awayTricode})`,
                      awayRows,
                      isPlayerJ1
                        ? [
                            'B_Away · 12/13 (53°) + 1/13 Club',
                            'C_Away · 12/13 (Name%360) + 1/13 Club',
                            'D_Away · 12/13 (Name+EffJersey) + 1/13 DSC',
                          ]
                        : [
                            `B_Away · ${matrixData.awayTricode} (${aDegs[0]}°)`,
                            `C_Away · ${matrixData.awayFullName} (${aDegs[1]}°)`,
                            matrixData.gematriaMode === 'SCENARIO_C'
                              ? `D_Away · Arena + DSC (${aDegs[2]}°)`
                              : `D_Away · ${matrixData.awayTricode} + Arena (${aDegs[2]}°)`,
                          ],
                      false,
                    )}
                </div>
              )}
            </>
          ) : null}
        </div>
      </section>

      {/* Panel 2: Reference Table of 365 Official NCAA Division I Teams, EnglishGem & Zero-NULL Arenas */}
      <section className="panel">
        <div className="panel-header">
          <div className="panel-title-group">
            <h2 className="panel-title">
              <MapPin size={18} style={{ color: 'var(--teal-400)' }} />
              <span>جدول مرجع ۳۶۵ تیم رسمی NCAA Division I، جمتریای EnglishGem (A=1..T=400) و مختصات ۱۰۰٪ بدون NULL ورزشگاه‌ها</span>
            </h2>
            <p className="panel-desc">
              پوشش کامل ۱۵۰ تیم اصلی کنفرانس‌های ACC، SEC، Big Ten، Big 12، Big East، Mountain West، WCC، AAC، A-10 و کالشی + تمامی ۳۶۵ تیم D1 و زمین‌های بی‌طرف داخلی و بین‌المللی (Las Vegas، NYC، Bahamas، Hawaii، Cancun، Puerto Rico)
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <button
              id="btn-ref-scope-major"
              type="button"
              className={`preset-pill ${teamsScopeFilter === 'KALSHI_D1_MAJOR' ? 'selected' : ''}`}
              onClick={() => setTeamsScopeFilter('KALSHI_D1_MAJOR')}
            >
              KALSHI_D1_MAJOR ({formatNum(teamsRef?.kalshiMajorTeamsCount ?? 150)})
            </button>
            <button
              id="btn-ref-scope-all"
              type="button"
              className={`preset-pill ${teamsScopeFilter === 'FULL_D1_ALL' ? 'selected' : ''}`}
              onClick={() => setTeamsScopeFilter('FULL_D1_ALL')}
            >
              FULL_D1_ALL ({formatNum(teamsRef?.totalD1Teams ?? 365)})
            </button>
            <input
              id="input-search-d1-teams"
              type="text"
              className="input mono"
              style={{ width: 220 }}
              placeholder="جستجوی DUKE / ACC / Durham..."
              value={teamTableSearch}
              onChange={(e) => setTeamTableSearch(e.target.value)}
            />
            <span className="chip chip-teal">
              <Globe2 size={13} />
              نمایش {formatNum(filteredD1Teams.length)} تیم + {formatNum(neutralVenues.length)} سالن زمین بی‌طرف
            </span>
          </div>
        </div>

        <div className="table-scroll" style={{ maxHeight: 460 }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Tricode</th>
                <th>Official University Full Name</th>
                <th>Conference</th>
                <th>Scope</th>
                <th>TRICODE Gem / DEG</th>
                <th>FULL_NAME Gem / DEG</th>
                <th>Default Campus Arena</th>
                <th>City / State</th>
                <th>Lat, Lon</th>
                <th>IANA Timezone</th>
              </tr>
            </thead>
            <tbody>
              {filteredD1Teams.map((t, idx) => (
                <tr key={`${t.tricode}-${t.espn_id}`}>
                  <td>{idx + 1}</td>
                  <td className="mono" style={{ color: 'var(--gold-400)', fontWeight: 700 }}>{t.tricode}</td>
                  <td>{t.full_name}</td>
                  <td>{t.conference}</td>
                  <td>
                    <span className={`chip mono ${t.is_kalshi_major ? 'chip-gold' : ''}`} style={{ fontSize: '0.68rem' }}>
                      {t.is_kalshi_major ? 'MAJOR_150' : 'D1'}
                    </span>
                  </td>
                  <td className="mono">
                    {t.tricode_gem} → <strong>{t.tricode_deg}°</strong>
                  </td>
                  <td className="mono">
                    {t.full_name_gem} → <strong>{t.full_name_deg}°</strong>
                  </td>
                  <td>{t.default_arena}</td>
                  <td>
                    {t.city}, {t.state}
                  </td>
                  <td className="mono">
                    {t.lat.toFixed(4)}, {t.lon.toFixed(4)}
                  </td>
                  <td className="mono">{t.tz}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {neutralVenues.length > 0 && (
          <div className="panel-body" style={{ borderTop: '1px solid var(--border-hairline)' }}>
            <div className="field-label" style={{ marginBottom: 8 }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <Compass size={14} style={{ color: 'var(--gold-400)' }} />
                سالن‌های زمین بی‌طرف و تورنمنت‌های دانشگاهی (March Madness، Maui Invitational هاوایی، Battle 4 Atlantis باهاما، لاس‌وگاس، نیویورک، کانکون و ...):
              </span>
            </div>
            <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap', maxHeight: 165, overflowY: 'auto' }}>
              {neutralVenues.map((nv) => (
                <span key={`${nv.arena_name}-${nv.arena_city}`} className="chip mono">
                  {nv.arena_name} ({nv.arena_city}{nv.arena_state ? `, ${nv.arena_state}` : ''}) · {nv.lat.toFixed(4)},{nv.lon.toFixed(4)} · {nv.tz}
                </span>
              ))}
            </div>
          </div>
        )}
      </section>
    </div>
  );
};
