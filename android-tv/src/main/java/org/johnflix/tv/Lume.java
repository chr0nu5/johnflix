package org.johnflix.tv;

import android.app.Activity;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.os.*;
import android.text.*;
import android.util.*;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.net.*;
import java.util.concurrent.*;
import org.json.JSONObject;
import static android.view.ViewGroup.LayoutParams.*;
import static android.graphics.drawable.GradientDrawable.Orientation.*;
import static org.johnflix.tv.Catalog.*;

abstract class Lume extends Activity {
    static final int INK = 0xff0e0e0e, PAPER = 0xfffffbf3, EMBER = 0xffff693d, SOFT = 0xffc4c1ba;
    final Handler main = new Handler(Looper.getMainLooper());
    final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final ExecutorService art = Executors.newFixedThreadPool(3);
    private final LruCache<String, Bitmap> cache = new LruCache<>(24 * 1024 * 1024) {
        @Override protected int sizeOf(String key, Bitmap bitmap) { return bitmap.getByteCount(); }
    };
    Typeface sans, bold, serif, italic;
    LinearLayout page;
    private float ratio;
    volatile int generation;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        ratio = getResources().getDisplayMetrics().widthPixels / 960f;
        sans = Typeface.createFromAsset(getAssets(), "Manrope500-Regular.ttf");
        bold = Typeface.createFromAsset(getAssets(), "Manrope800-Regular.ttf");
        serif = Typeface.createFromAsset(getAssets(), "BodoniModa500-Regular.ttf");
        italic = Typeface.createFromAsset(getAssets(), "BodoniModa450-Italic.ttf");
        getWindow().setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(INK));
        getWindow().getDecorView().setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
    }

    int px(int n) { return n <= 0 ? n : Math.round(ratio * n); }

    <T extends View> T add(ViewGroup parent, T v, int w, int h) {
        parent.addView(v, px(w), px(h));
        return v;
    }
    void space(LinearLayout parent, int n) { add(parent, new Space(this), n, n); }
    LinearLayout stack(boolean horizontal) {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(horizontal ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
        if (horizontal) l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }
    LinearLayout row(ViewGroup parent) {
        HorizontalScrollView scroller = add(parent, new HorizontalScrollView(this), MATCH_PARENT, WRAP_CONTENT);
        scroller.setHorizontalScrollBarEnabled(false);
        scroller.setFocusable(false);
        LinearLayout content = add(scroller, stack(true), WRAP_CONTENT, WRAP_CONTENT);
        content.setPadding(px(4), px(6), px(4), px(6));
        return content;
    }
    void canvas() {
        generation++;
        ScrollView scroll = new ScrollView(this);
        scroll.setVerticalScrollBarEnabled(false);
        scroll.setFocusable(false);
        page = add(scroll, stack(false), MATCH_PARENT, WRAP_CONTENT);
        page.setPadding(px(40), px(14), px(40), px(40));
        setContentView(scroll);
    }
    TextView text(ViewGroup parent, String label, int size, Typeface face, int color) {
        TextView v = add(parent, new TextView(this), WRAP_CONTENT, WRAP_CONTENT);
        v.setTypeface(face);
        v.setTextColor(color);
        v.setTextSize(TypedValue.COMPLEX_UNIT_PX, px(size));
        v.setText(label);
        v.setGravity(Gravity.CENTER_VERTICAL);
        v.setMaxLines(1);
        v.setEllipsize(TextUtils.TruncateAt.END);
        return v;
    }
    void heading(String name) {
        space(page, 11);
        text(page, name, 23, serif, PAPER);
    }
    TextView folio(LinearLayout parent, String label) {
        TextView v = text(parent, label, 10, bold, EMBER);
        v.setLetterSpacing(.16f);
        return v;
    }
    void logo(LinearLayout bar) {
        add(bar, new ImageView(this), 28, 28).setImageResource(R.drawable.mark);
        space(bar, 4);
        text(bar, "JohnFLIX", 20, bold, PAPER).setLetterSpacing(-.065f);
        space(bar, 22);
    }
    GradientDrawable shape(int fill, int edge, int corner) {
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(fill);
        bg.setCornerRadius(px(corner));
        bg.setStroke(px(2), edge);
        return bg;
    }
    void action(View v, Runnable click) {
        v.setFocusable(true);
        v.setOnClickListener(t -> click.run());
        v.setOnFocusChangeListener((t, focused) -> {
            float target = focused ? 1.035f : 1;
            t.animate().scaleX(target).scaleY(target).setDuration(145).start();
            if (t instanceof TextView label) {
                label.setTextColor(focused ? INK : PAPER);
                t.setBackground(shape(focused ? EMBER : 0xff232321, Color.TRANSPARENT, 28));
            } else t.setForeground(shape(Color.TRANSPARENT, focused ? EMBER : Color.TRANSPARENT, 7));
        });
    }
    TextView button(LinearLayout bar, String name, Runnable click) {
        TextView v = text(bar, name, 12, bold, PAPER);
        v.setBackground(shape(0xff232321, Color.TRANSPARENT, 28));
        v.setPadding(px(13), px(8), px(13), px(8));
        v.setMaxWidth(px(325));
        action(v, click);
        space(bar, 7);
        return v;
    }
    EditText field(LinearLayout parent, String hint, int width, int type) {
        EditText v = add(parent, new EditText(this), width, 42);
        v.setSingleLine();
        v.setShowSoftInputOnFocus(false);
        v.setOnClickListener(input -> {
            v.setShowSoftInputOnFocus(true);
            getSystemService(android.view.inputmethod.InputMethodManager.class).showSoftInput(v, 0);
        });
        v.setTextColor(PAPER);
        v.setHintTextColor(SOFT);
        v.setHint(hint);
        v.setInputType(type);
        v.setTypeface(sans);
        v.setPadding(px(14), 0, px(14), 0);
        v.setTextSize(TypedValue.COMPLEX_UNIT_PX, px(14));
        v.setOnFocusChangeListener((t, f) -> t.setBackground(shape(0xd9242422, f ? EMBER : 0xff403c38, 8)));
        v.setBackground(shape(0xd9242422, 0xff403c38, 8));
        v.setOnKeyListener((t, code, event) -> {
            if (code != KeyEvent.KEYCODE_DPAD_DOWN && code != KeyEvent.KEYCODE_DPAD_UP) return false;
            if (event.getAction() == KeyEvent.ACTION_DOWN) {
                View target = t.focusSearch(code == KeyEvent.KEYCODE_DPAD_DOWN ? View.FOCUS_DOWN : View.FOCUS_UP);
                if (target != null) target.requestFocus();
            }
            return true;
        });
        return v;
    }
    FrameLayout poster(ViewGroup parent, String url, int w, int h, boolean hero) {
        FrameLayout frame = add(parent, new FrameLayout(this), w, h);
        frame.setBackground(shape(0xff232321, Color.TRANSPARENT, 7));
        frame.setClipToOutline(true);
        ImageView image = add(frame, new ImageView(this), MATCH_PARENT, MATCH_PARENT);
        image.setScaleType(ImageView.ScaleType.CENTER_CROP);
        String id = generation + ":" + url;
        image.setTag(id);
        String key = (hero ? "large" : "small") + url;
        Bitmap hit = cache.get(key);
        if (hit != null) image.setImageBitmap(hit);
        else {
            int screen = generation;
            art.execute(() -> {
                if (screen != generation) return;
                try {
                    Bitmap loaded = read(url, hero);
                    if (loaded == null) return;
                    cache.put(key, loaded);
                    main.post(() -> {
                        if (screen != generation || !id.equals(image.getTag())) return;
                        image.setImageBitmap(loaded);
                        image.setAlpha(0f);
                        image.animate().alpha(1f).setDuration(290).start();
                    });
                } catch (Exception ignored) { /* Titles remain visible offline. */ }
            });
        }
        View shade = add(frame, new View(this), MATCH_PARENT, MATCH_PARENT);
        shade.setBackground(hero ?
                new GradientDrawable(LEFT_RIGHT, new int[]{INK, 0xe50e0e0e, 0x160e0e0e, 0x080e0e0e}) :
                new GradientDrawable(BOTTOM_TOP, new int[]{0xf70e0e0e, 0x440e0e0e, 0}));
        return frame;
    }
    private Bitmap read(String url, boolean hero) throws Exception {
        HttpURLConnection c = null;
        try {
            if (!url.isEmpty()) {
                URL target = new URL(url);
                if (!target.getProtocol().equals("https") && !target.getProtocol().equals("http")) return null;
                c = (HttpURLConnection) target.openConnection();
                c.setConnectTimeout(5000);
                c.setReadTimeout(8500);
            }
            try (InputStream source = c == null ? getAssets().open("lume.webp") : c.getInputStream()) {
                ByteArrayOutputStream data = new ByteArrayOutputStream();
                byte[] chunk = new byte[8192];
                for (int n; (n = source.read(chunk)) != -1;) {
                    if (data.size() + n > 8388608) return null;
                    data.write(chunk, 0, n);
                }
                byte[] bytes = data.toByteArray();
                BitmapFactory.Options opts = new BitmapFactory.Options();
                opts.inJustDecodeBounds = true;
                BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opts);
                opts.inJustDecodeBounds = false;
                opts.inSampleSize = 1;
                while (Math.max(opts.outWidth, opts.outHeight) / opts.inSampleSize > (hero ? 2304 : 650))
                    opts.inSampleSize *= 2;
                return BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opts);
            }
        } finally { if (c != null) c.disconnect(); }
    }

    LinearLayout hero(JSONObject item, String label) {
        return hero(page, item, label);
    }
    LinearLayout hero(ViewGroup parent, JSONObject item, String label) {
        FrameLayout frame = poster(parent, image(item), MATCH_PARENT, 248, true);
        LinearLayout box = add(frame, stack(false), MATCH_PARENT, MATCH_PARENT);
        box.setGravity(Gravity.CENTER_VERTICAL);
        box.setPadding(px(16), 0, px(8), 0);
        folio(box, label);
        String name = title(item);
        TextView title = text(box, name, name.length() > 26 ? 31 : name.length() > 16 ? 40 : 54, italic, PAPER);
        title.setMaxWidth(px(550));
        title.setPadding(0, 0, px(10), 0);
        text(box, meta(item), 12, bold, PAPER);
        String summary = first(item, "tagline", "description", "reason");
        if (!summary.isEmpty()) {
            space(box, 8);
            TextView desc = text(box, summary, 13, sans, SOFT);
            desc.setMaxWidth(px(416));
            desc.setMaxLines(2);
        }
        space(box, 9);
        return row(box);
    }

    void card(LinearLayout rail, JSONObject item, Runnable open) {
        FrameLayout tile = poster(rail, image(item), 194, 109, false);
        TextView name = text(tile, title(item), 13, bold, PAPER);
        FrameLayout.LayoutParams params = (FrameLayout.LayoutParams) name.getLayoutParams();
        params.gravity = Gravity.BOTTOM;
        name.setPadding(px(10), 0, px(9), px(9));
        action(tile, open);
        tile.setContentDescription(title(item));
        space(rail, 11);
    }
    void notice(String message) { Toast.makeText(this, message, Toast.LENGTH_SHORT).show(); }
    @Override protected void onDestroy() {
        generation++;
        main.removeCallbacksAndMessages(null);
        art.shutdownNow();
        worker.shutdown();
        super.onDestroy();
    }
}
