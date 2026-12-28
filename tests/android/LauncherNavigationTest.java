package io.github.russianranger.lsb;

import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.Bundle;
import android.os.Looper;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import java.io.File;
import java.io.FileOutputStream;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.annotation.LooperMode;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33,manifest=Config.NONE,qualifiers="w920dp-h520dp-land-mdpi")
@LooperMode(LooperMode.Mode.PAUSED)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class LauncherNavigationTest {
    private static LauncherChrome shell(MainActivity a) {
        FrameLayout container=a.findViewById(android.R.id.content);
        return (LauncherChrome)container.getChildAt(0);
    }
    private static Button tab(MainActivity a,String title){return shell(a).findViewWithTag("nav:"+title);}
    private static void layout(View view,int width,int height){
        view.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(height,View.MeasureSpec.EXACTLY));
        view.layout(0,0,width,height);
        Shadows.shadowOf(Looper.getMainLooper()).idle();
    }
    private static void capture(View view,String name)throws Exception {
        Bitmap bitmap=Bitmap.createBitmap(view.getWidth(),view.getHeight(),Bitmap.Config.ARGB_8888);
        view.draw(new Canvas(bitmap));
        File output=new File("out/ui-previews",name+".png");
        output.getParentFile().mkdirs();
        try(FileOutputStream file=new FileOutputStream(output)){assertTrue(bitmap.compress(Bitmap.CompressFormat.PNG,100,file));}
        bitmap.recycle();
    }
    @Test public void landscapeDestinationsAndCanonicalSettings()throws Exception{
        ActivityController<MainActivity> lifecycle=Robolectric.buildActivity(MainActivity.class).setup();
        try {
            MainActivity a=lifecycle.get();
            assertEquals(LinearLayout.HORIZONTAL,shell(a).getOrientation());
            for(String name:LauncherChrome.TABS){
                tab(a,name).performClick();
                layout(shell(a),920,520);
                assertTrue(name,tab(a,name).isSelected());
                for(String destination:LauncherChrome.TABS)assertTrue(tab(a,destination).isShown());
                if(name.equals("Settings")||name.equals("Build")||name.equals("Play"))capture(shell(a),"launcher-"+name.toLowerCase(java.util.Locale.ROOT)+"-landscape");
            }
            tab(a,"Settings").performClick();
            a.onBackPressed();
            assertTrue(tab(a,"Play").isSelected());
        } finally {lifecycle.pause().stop().destroy();}
    }
    @Test @Config(qualifiers="w360dp-h640dp-port-mdpi")
    public void narrowScreenKeepsEveryTabInReach()throws Exception{
        ActivityController<MainActivity> lifecycle=Robolectric.buildActivity(MainActivity.class).setup();
        try {
            MainActivity a=lifecycle.get();
            tab(a,"Settings").performClick();
            LauncherChrome shell=shell(a);
            layout(shell,360,640);
            assertEquals(LinearLayout.VERTICAL,shell.getOrientation());
            int[] position=new int[2];
            for(String name:LauncherChrome.TABS){
                Button button=tab(a,name);
                button.getLocationInWindow(position);
                assertTrue(name,button.getHeight()>=48&&button.getWidth()>=48);
                assertTrue(name,position[0]>=0&&position[0]+button.getWidth()<=360);
            }
            capture(shell,"launcher-settings-narrow");
        } finally {lifecycle.pause().stop().destroy();}
    }
    @Test public void gameMenuMapsToControllerAndBackReturnsToViewerAfterRecreation(){
        Intent intent=new Intent(RuntimeEnvironment.getApplication(),MainActivity.class)
            .putExtra("tab","Settings").putExtra("settings_group","controller").putExtra("from_game",true);
        ActivityController<MainActivity> first=Robolectric.buildActivity(MainActivity.class,intent).setup();
        Bundle saved=new Bundle();
        first.pause().saveInstanceState(saved).stop().destroy();
        ActivityController<MainActivity> restored=Robolectric.buildActivity(MainActivity.class,intent).create(saved).start().resume().visible();
        try {
            MainActivity a=restored.get();layout(shell(a),920,520);
            assertTrue(tab(a,"Settings").isSelected());
            assertNotNull(shell(a).findViewWithTag("deadzone"));
            a.onBackPressed();
            assertTrue(a.isFinishing());
        } finally {restored.pause().stop().destroy();}
    }
}
