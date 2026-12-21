package org.johnflix.tv;

import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

public class CatalogTest {
    @Test public void releaseOnlyAcceptsHttpsOrigins() throws Exception {
        assertEquals("https://example.org:9443", Catalog.origin(" https://example.org:9443/ ", false));
        for (String address : new String[]{"http://127.0.0.1:8128", "http://example.org", "https://user@example.org",
                "https://example.org/path", "https://example.org#fragment", "https://example.org?query", "//example.org"}) {
            assertThrows(IllegalArgumentException.class, () -> Catalog.origin(address, false));
        }
        assertEquals("http://127.0.0.1:8128", Catalog.origin("http://127.0.0.1:8128", true));
        assertThrows(IllegalArgumentException.class, () -> Catalog.origin("http://example.org", true));
    }

    @Test public void onlyFollowAnExplicitDifferentEpisode() throws Exception {
        JSONObject episode = new JSONObject("{hash:'e1', type:'episode', next_episode:{hash:'e2'}}");
        assertEquals("e2", Catalog.next(episode));
        assertEquals("", Catalog.next(episode.put("type", "movie")));
        assertEquals("", Catalog.next(episode.put("type", "episode").put("hash", "e2")));
        assertEquals("", Catalog.next(episode.put("next_episode", JSONObject.NULL)));
        assertThrows(IllegalArgumentException.class, () -> Catalog.key(new JSONObject().put("hash", "../auth")));
    }

    @Test public void resumeUsesSecondsNotPercentages() throws Exception {
        JSONObject title = new JSONObject("{duration:120,progress:20,current_time:24}");
        assertEquals(24000, Catalog.resume(title));
        assertEquals(36000, Catalog.resume(title.put("progress", new JSONObject().put("time", 36))));
        assertEquals(0, Catalog.resume(title.put("duration", 36)));
    }

    @Test public void paginatedOrFlat() throws Exception {
        JSONObject page = new JSONObject("{page:1,total_pages:2,results:[{hash:'m',name:'Series',type:'media'}]}");
        assertTrue(Catalog.more(page));
        assertTrue(Catalog.series(Catalog.list(page).get(0)));
        assertEquals("Series", Catalog.title(Catalog.list(page.getJSONArray("results")).get(0)));
        assertFalse(Catalog.more(page.put("page", 2)));
    }
}
