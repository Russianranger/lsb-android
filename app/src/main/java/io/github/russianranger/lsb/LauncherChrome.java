package io.github.russianranger.lsb;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.Locale;
import java.util.function.Consumer;

/** Shared navigation and surfaces for the native launcher. */
final class LauncherChrome extends LinearLayout {
    static final int INK=0xff101c27, SURFACE=0xff1a2b3a, BORDER=0xff344b5b;
    static final int TEAL=0xff92e0dc, GOLD=0xffe3c79a, TEXT=0xffedf1ed, MUTED=0xffafc1cf;
    static final String[] TABS={"Play","Client","Server","Build","Settings","Tools"};
    final LinearLayout body;
    final boolean wide;

    LauncherChrome(Context context, String page, String version, Consumer<String> navigate) {
        super(context);
        wide=context.getResources().getConfiguration().screenWidthDp>=600;
        setOrientation(wide?HORIZONTAL:VERTICAL);
        setBackgroundColor(0xff111e2c);
        String selected=page;
        for(String extra:new String[]{"Setup","Advanced","Runtime","Diagnostics","Profile"})
            if(extra.equals(page)) selected="Tools";

        LinearLayout nav=new LinearLayout(context);
        nav.setOrientation(wide?VERTICAL:HORIZONTAL);
        nav.setBackgroundColor(INK);
        nav.setPadding(dp(wide?7:2),dp(wide?7:2),dp(wide?7:2),dp(wide?7:2));
        if(wide){
            ScrollView rail=new ScrollView(context);
            rail.setFillViewport(true);
            rail.setVerticalScrollBarEnabled(false);
            rail.addView(nav);
            addView(rail,new LayoutParams(dp(122),-1));
            TextView brand=text("◇  LSB",25,GOLD);
            brand.setTypeface(Typeface.SERIF,Typeface.BOLD);
            brand.setPadding(dp(5),0,0,0);
            nav.addView(brand);
            TextView edition=text(context.getPackageName().endsWith(".restoretest")?"RESTORE TEST":"LAUNCHER",10,MUTED);
            edition.setLetterSpacing(.14f);
            edition.setPadding(dp(8),0,0,dp(9));
            nav.addView(edition);
        } else {
            addView(nav,new LayoutParams(-1,-2));
        }
        for(String name:TABS){
            boolean active=name.equals(selected);
            Button button=new Button(context);
            button.setAllCaps(false);
            button.setText(name);
            button.setTextColor(active?TEAL:TEXT);
            button.setTextSize(wide?14:11);
            button.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
            button.setGravity(wide?(Gravity.START|Gravity.CENTER_VERTICAL):Gravity.CENTER);
            button.setMinWidth(0);
            button.setMinimumWidth(0);
            button.setMinHeight(dp(48));
            button.setPadding(dp(wide?9:1),dp(wide?6:3),dp(wide?3:1),dp(wide?6:3));
            Drawable glyph=icon(context,name);
            glyph.setBounds(0,0,dp(wide?20:16),dp(wide?20:16));
            glyph.setTint(active?TEAL:MUTED);
            button.setCompoundDrawablesRelative(wide?glyph:null,wide?null:glyph,null,null);
            button.setCompoundDrawablePadding(dp(wide?8:1));
            button.setBackground(surface(context,active?0xff233b49:INK,active?0xff50777e:INK));
            button.setSelected(active);
            button.setTag("nav:"+name);
            button.setOnClickListener(v->navigate.accept(name));
            LayoutParams slot=wide?new LayoutParams(-1,-2):new LayoutParams(0,-2,1);
            slot.setMargins(dp(1),dp(wide?2:0),dp(1),dp(wide?2:0));
            nav.addView(button,slot);
        }
        if(wide){
            nav.addView(new View(context),new LayoutParams(1,0,1));
            TextView build=text("LSB  "+version,11,MUTED);
            build.setPadding(dp(8),dp(9),0,0);
            nav.addView(build);
        }
        View divider=new View(context);
        divider.setBackgroundColor(BORDER);
        addView(divider,wide?new LayoutParams(dp(1),-1):new LayoutParams(-1,dp(1)));
        body=new LinearLayout(context);
        body.setOrientation(VERTICAL);
        body.setPadding(dp(wide?17:9),0,dp(wide?17:9),0);
        addView(body,wide?new LayoutParams(0,-1,1):new LayoutParams(-1,0,1));
    }

    void header(String page, String returnLabel, Runnable back) {
        LinearLayout row=new LinearLayout(getContext());
        row.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout title=new LinearLayout(getContext());
        title.setOrientation(VERTICAL);
        title.setPadding(0,dp(6),0,dp(5));
        TextView section=text(page.equals("Build")?"SERVER":"LAUNCHER",10,GOLD);
        section.setLetterSpacing(.14f);
        title.addView(section);
        String name=page;
        switch(page){
            case "Play": name="Play Final Fantasy XI"; break;
            case "Server": name="Managed server"; break;
            case "Build": name="Build workspace"; break;
            case "Setup": name="Guided setup"; break;
            case "Runtime": name="Runtime tools"; break;
            case "Diagnostics": name="Diagnostics and history"; break;
            case "Advanced": name="Maintenance"; break;
            case "Profile": name="Historical profile"; break;
        }
        TextView heading=text(name,wide?29:25,TEXT);
        heading.setTypeface(Typeface.SERIF,Typeface.NORMAL);
        title.addView(heading);
        row.addView(title,new LayoutParams(0,-2,1));
        if(!returnLabel.isEmpty()){
            Button button=new Button(getContext());
            button.setText(returnLabel);
            button.setContentDescription(returnLabel);
            button.setAllCaps(false);
            button.setTextSize(13);
            button.setTextColor(TEAL);
            button.setMinHeight(dp(48));
            button.setMaxWidth(dp(wide?190:145));
            button.setBackground(surface(getContext(),INK,BORDER));
            button.setOnClickListener(v->back.run());
            row.addView(button);
        }
        body.addView(row,new LayoutParams(-1,-2));
    }
    private TextView text(String value,int size,int color){
        TextView text=new TextView(getContext());
        text.setText(value);text.setTextSize(size);text.setTextColor(color);
        return text;
    }
    private int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}

    static Drawable surface(Context c,int fill,int stroke){
        float density=c.getResources().getDisplayMetrics().density;
        StateListDrawable states=new StateListDrawable();
        states.addState(new int[]{android.R.attr.state_focused},shape(density,fill,TEAL,2));
        states.addState(new int[0],shape(density,fill,stroke,1));
        return new RippleDrawable(ColorStateList.valueOf(0x445ac1bb),states,null);
    }
    private static GradientDrawable shape(float d,int fill,int stroke,int width){
        GradientDrawable shape=new GradientDrawable();
        shape.setCornerRadius(8*d);
        shape.setColor(fill);
        shape.setStroke(Math.max(1,Math.round(width*d)),stroke);
        return shape;
    }
    static Drawable icon(Context c,String key){return new Glyph(c,key.toLowerCase(Locale.ROOT));}

    private static final class Glyph extends Drawable {
        private final String key;
        private final Paint pen=new Paint(Paint.ANTI_ALIAS_FLAG);
        private final int size;
        Glyph(Context c,String key){
            this.key=key;size=Math.round(20*c.getResources().getDisplayMetrics().density);
            pen.setColor(TEAL);pen.setStyle(Paint.Style.STROKE);pen.setStrokeWidth(1.6f);
            pen.setStrokeJoin(Paint.Join.ROUND);pen.setStrokeCap(Paint.Cap.ROUND);
        }
        private void line(Canvas c,float... xy){
            Path p=new Path();p.moveTo(xy[0],xy[1]);
            for(int i=2;i<xy.length;i+=2)p.lineTo(xy[i],xy[i+1]);
            c.drawPath(p,pen);
        }
        @Override public void draw(Canvas c){
            int saved=c.save();
            c.translate(getBounds().left,getBounds().top);
            c.scale(getBounds().width()/24f,getBounds().height()/24f);
            switch(key){
                case "play":line(c,7,4,20,12,7,20,7,4);break;
                case "client":case "client-updates":case "display-performance":
                    c.drawRoundRect(3,3,21,16,2,2,pen);line(c,12,16,12,21);line(c,8,21,16,21);
                    if(key.equals("display-performance"))line(c,6,12,10,8,13,10,18,6);break;
                case "solo-rules":case "server":
                    c.drawRoundRect(3,3,21,10,2,2,pen);c.drawRoundRect(3,14,21,21,2,2,pen);
                    line(c,6,6.5f,8,6.5f);line(c,6,17.5f,8,17.5f);break;
                case "build":case "build-defaults":
                    line(c,3,21,13,11);line(c,10,8,15,3,21,9,16,14,10,8);break;
                case "settings":
                    for(int i=0;i<3;i++){int y=5+i*7,x=i==1?16:8;line(c,3,y,x-2,y);c.drawCircle(x,y,2,pen);line(c,x+2,y,21,y);}break;
                case "tools":c.drawRoundRect(3,8,21,20,2,2,pen);line(c,8,8,8,5,16,5,16,8);line(c,3,12,10,14,14,14,21,12);break;
                case "connection-login":c.drawCircle(9,7,3,pen);c.drawArc(3,12,15,23,180,180,false,pen);line(c,14,13,21,13,18,10);line(c,21,13,18,16);break;
                case "controller":
                    line(c,7,6,17,6,20,9,22,17,21,19,18,18,15,15,9,15,6,18,3,19,2,17,4,9,7,6);line(c,5,11,10,11);line(c,7.5f,9,7.5f,13);c.drawCircle(16,10,0.5f,pen);c.drawCircle(18,12,0.5f,pen);break;
                case "diagnostics-capture":line(c,2,13,6,13,9,5,13,19,16,9,18,13,22,13);break;
                case "search":c.drawCircle(10,10,6,pen);line(c,15,15,21,21);break;
            }
            c.restoreToCount(saved);
        }
        @Override public int getIntrinsicWidth(){return size;}
        @Override public int getIntrinsicHeight(){return size;}
        @Override public void setAlpha(int a){pen.setAlpha(a);invalidateSelf();}
        @Override public void setColorFilter(ColorFilter filter){pen.setColorFilter(filter);invalidateSelf();}
        @Override public void setTint(int tint){pen.setColor(tint);invalidateSelf();}
        @Override public int getOpacity(){return PixelFormat.TRANSLUCENT;}
    }
}
