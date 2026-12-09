/* eslint-disable @next/next/no-img-element -- poster URLs are set by the admin, any host */
import { mediaUrl, monthShort, dayNum } from "@/lib/api";

/** The production poster. Uses events.poster_url (uploaded in Konten) when there is one; otherwise draws
 * a stand-in poster (green curtain, gold title) so the page never looks empty. */
export default function Poster({ title, url, brand, date, small }: {
  title: string; url?: string | null; brand?: string; date?: string; small?: boolean;
}) {
  return (
    <div className={`poster${small ? " sm" : ""}`}>
      {url ? (
        <img src={mediaUrl(url)} alt={`Poster ${title}`} />
      ) : (
        <div className="poster-art curtain" role="img" aria-label={`Poster ${title}`}>
          <span className="p-light" />
          {brand && <span className="p-brand">{brand} mempersembahkan</span>}
          <span className="p-title gold-text">{title}</span>
          {date && <span className="p-date">{dayNum(date)} {monthShort(date)} {new Date(date).getFullYear()}</span>}
        </div>
      )}
    </div>
  );
}
