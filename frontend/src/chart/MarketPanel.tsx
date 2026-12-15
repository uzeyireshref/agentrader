import { useMemo, useState } from "react";
import { searchMarkets } from "./chartCommands";
import Icon from "./ChartIcon";
import type { Market } from "../types";

type Props = {
  hidden: boolean;
  markets: Market[];
  symbol: string;
  setSymbol: (symbol: string) => void;
  favorites: string[];
  recentSymbols: string[];
  toggleFavorite: (symbol: string) => void;
  catalogError: boolean;
  refreshCatalog: () => void;
};

const pageSize = 80;

export default function MarketPanel({
  hidden, markets, symbol, setSymbol, favorites, recentSymbols,
  toggleFavorite, catalogError, refreshCatalog,
}: Props) {
  const [query, setQuery] = useState("");
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const [marketLimit, setMarketLimit] = useState(pageSize);
  const matchedMarkets = useMemo(
    () => searchMarkets(markets, query).filter((m) => !favoritesOnly || favorites.includes(m.symbol)),
    [markets, query, favoritesOnly, favorites],
  );
  const filtered = matchedMarkets.slice(0, marketLimit);
  return (
    <div
      id="market-panel"
      className="shell-markets"
      hidden={hidden}
    >
      <label className="search">
        <Icon name="search" />
        <input
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setMarketLimit(pageSize);
          }}
          placeholder="Sözleşme ara"
          aria-label="Coin ara"
        />
        <kbd>/</kbd>
      </label>
      <div
        className="watchlist-filters"
        role="group"
        aria-label="Piyasa listesi filtresi"
      >
        <button
          aria-pressed={!favoritesOnly}
          onClick={() => {
            setFavoritesOnly(false);
            setMarketLimit(pageSize);
          }}
        >
          Tümü
        </button>
        <button
          aria-pressed={favoritesOnly}
          onClick={() => {
            setFavoritesOnly(true);
            setMarketLimit(pageSize);
          }}
        >
          <Icon name="star" />
          Favoriler
        </button>
      </div>
      {!query &&
        !favoritesOnly &&
        recentSymbols.some((s) =>
          markets.some((m) => m.symbol === s),
        ) && (
          <div
            className="recent-markets"
            aria-label="Son kullanılan sözleşmeler"
          >
            <span>Son kullanılan</span>
            <div>
              {recentSymbols
                .filter((s) => markets.some((m) => m.symbol === s))
                .slice(0, 4)
                .map((s) => (
                  <button
                    key={s}
                    onClick={() => setSymbol(s)}
                    aria-label={s + " sözleşmesine dön"}
                  >
                    {s.replace(/USDT$/, "")}
                  </button>
                ))}
            </div>
          </div>
        )}
      <div className="list-caption">
        <span>SÖZLEŞME</span>
        <span>{matchedMarkets.length} SONUÇ</span>
      </div>
      <div className="market-list">
        {filtered.map((m) => (
          <div key={m.symbol} className="market-row-wrap">
            <button
              className={
                "market-row " +
                (symbol === m.symbol ? "selected" : "")
              }
              aria-pressed={symbol === m.symbol}
              onClick={() => setSymbol(m.symbol)}
            >
              <span className="coin-icon">
                {m.base_asset.slice(0, 1)}
              </span>
              <span className="market-name">
                <b>
                  {m.base_asset}
                  <small>USDT</small>
                </b>
                <small>Sürekli vadeli</small>
              </span>
              <span className="quote">USD-M</span>
            </button>
            <button
              className="market-favorite"
              aria-label={m.symbol + " favorisi"}
              aria-pressed={favorites.includes(m.symbol)}
              title={
                favorites.includes(m.symbol)
                  ? "Favorilerden çıkar"
                  : "Favorilere ekle"
              }
              onClick={() => toggleFavorite(m.symbol)}
            >
              <Icon name="star" />
            </button>
          </div>
        ))}
        {matchedMarkets.length > marketLimit && (
          <button
            className="market-more"
            onClick={() => setMarketLimit((n) => n + pageSize)}
          >
            {pageSize} sözleşme daha göster
          </button>
        )}
        {!markets.length && !catalogError && (
          <p className="aside-note">Piyasalar yükleniyor…</p>
        )}
        {catalogError && (
          <div className="aside-note">
            <p>Piyasa listesi alınamadı.</p>
            <button className="text-button" onClick={refreshCatalog}>
              Yeniden dene
            </button>
          </div>
        )}
        {matchedMarkets.length === 0 && markets.length > 0 && (
          <p className="aside-note">
            {favoritesOnly && !query
              ? "Henüz favori sözleşme yok. Yıldız ile kendi listeni oluştur."
              : "Eşleşen sözleşme yok."}
          </p>
        )}
      </div>
      <div className="aside-footer">
        Binance Demo USD-M
        <small>
          {markets.length || "—"} USDT sözleşmesi · Son işlem fiyatı
        </small>
      </div>
    </div>
  );
}
