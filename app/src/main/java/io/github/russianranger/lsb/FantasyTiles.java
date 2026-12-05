package io.github.russianranger.lsb;

import android.content.Context;
import android.graphics.*;
import android.graphics.drawable.Drawable;
import android.view.*;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.*;
import java.util.*;

/** Compact section selectors; the selected panel spans the row below them. */
public final class FantasyTiles extends LinearLayout {
    private static final int TEXT=LauncherChrome.TEXT;
    private final ArrayList<Entry> entries=new ArrayList<>();
    private String selected="";
    private int columns;
    private final java.util.function.Consumer<String> selectionChanged;
    private static final class Entry {
        final String title; final View body; final String actionLabel; final Runnable action;
        Entry(String title,View body,String actionLabel,Runnable action){this.title=title;this.body=body;this.actionLabel=actionLabel;this.action=action;}
    }
    public FantasyTiles(Context context,String selected,java.util.function.Consumer<String> changed){
        super(context);setOrientation(VERTICAL);this.selected=selected;selectionChanged=changed;
    }
    public void addSection(String title,View body){entries.add(new Entry(title,body,null,null));}
    public void addAction(String title,String label,Runnable action){entries.add(new Entry(title,null,label,action));}
    private int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    static int columnsFor(float widthDp,float fontScale){
        float usable=widthDp/Math.max(1f,fontScale);
        return usable>=680?3:usable>=290?2:1;
    }
    @Override protected void onMeasure(int widthSpec,int heightSpec){
        int next=columnsFor(MeasureSpec.getSize(widthSpec)/getResources().getDisplayMetrics().density,getResources().getConfiguration().fontScale);
        if(next!=columns){columns=next;rebuild();}
        super.onMeasure(widthSpec,heightSpec);
    }
    void select(String title){
        selected=title.equals(selected)?"":title;selectionChanged.accept(selected);rebuild();
    }
    private void rebuild(){
        for(Entry e:entries)if(e.body!=null&&e.body.getParent()!=null)((android.view.ViewGroup)e.body.getParent()).removeView(e.body);
        removeAllViews();
        for(int start=0;start<entries.size();start+=Math.max(1,columns)){
            LinearLayout row=new LinearLayout(getContext());row.setBaselineAligned(false);
            addView(row,new LayoutParams(-1,-2));Entry expanded=null;
            for(int col=0;col<Math.max(1,columns);col++){
                LayoutParams cell=new LayoutParams(0,-1,1);cell.setMargins(dp(4),dp(5),dp(4),dp(5));
                if(start+col>=entries.size()){row.addView(new View(getContext()),cell);continue;}
                Entry e=entries.get(start+col);boolean open=e.body!=null&&e.title.equals(selected);
                TextView tile=new TextView(getContext());tile.setText("◇  "+e.title+"\n"+(e.action!=null?e.actionLabel+"  →":open?"Close  −":"Open  +"));
                tile.setTextColor(open?LauncherChrome.TEAL:TEXT);tile.setTextSize(15);tile.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
                tile.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);tile.setPadding(dp(12),dp(8),dp(12),dp(8));tile.setMinHeight(dp(62));
                tile.setBackground(LauncherChrome.surface(getContext(),open?0xff233b49:LauncherChrome.SURFACE,open?0xff50777e:LauncherChrome.BORDER));
                tile.setClickable(true);tile.setFocusable(true);tile.setSelected(open);
                tile.setContentDescription(e.title+(e.action!=null?", "+e.actionLabel:", "+(open?"expanded":"collapsed")));
                tile.setAccessibilityDelegate(new View.AccessibilityDelegate(){
                    @Override public void onInitializeAccessibilityNodeInfo(View host,AccessibilityNodeInfo info){
                        super.onInitializeAccessibilityNodeInfo(host,info);info.setClassName(Button.class.getName());
                    }
                });
                tile.setOnClickListener(v->{if(e.action!=null)e.action.run();else select(e.title);});row.addView(tile,cell);if(open)expanded=e;
            }
            if(expanded!=null){LayoutParams detail=new LayoutParams(-1,-2);detail.setMargins(dp(4),0,dp(4),dp(8));addView(expanded.body,detail);}
        }
    }
    /** Shared launcher card surface used by task panels and backup rows. */
    static final class Panel extends Drawable {
        private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
        private final float scale;private final boolean active;
        Panel(float scale,boolean active){this.scale=scale;this.active=active;}
        @Override public void draw(Canvas canvas){
            Rect b=getBounds();float s=scale;RectF box=new RectF(b.left+s,b.top+s,b.right-s,b.bottom-s);
            paint.setStyle(Paint.Style.FILL);paint.setColor(active?0xff233b49:LauncherChrome.SURFACE);
            canvas.drawRoundRect(box,8*s,8*s,paint);
            paint.setStyle(Paint.Style.STROKE);paint.setStrokeWidth(s);paint.setColor(active?LauncherChrome.TEAL:LauncherChrome.BORDER);
            canvas.drawRoundRect(box,8*s,8*s,paint);
        }
        @Override public void setAlpha(int alpha){paint.setAlpha(alpha);}
        @Override public void setColorFilter(ColorFilter filter){paint.setColorFilter(filter);}
        @Override public int getOpacity(){return PixelFormat.TRANSLUCENT;}
    }
}
