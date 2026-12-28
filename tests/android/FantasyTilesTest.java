package io.github.russianranger.lsb;

import android.content.Context;
import android.view.*;
import android.widget.*;
import java.lang.reflect.Field;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.*;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33,manifest=Config.NONE,qualifiers="w920dp-h520dp-mdpi")
@LooperMode(LooperMode.Mode.PAUSED)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class FantasyTilesTest {
    private static void layout(View view,int width){
        view.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(0,View.MeasureSpec.UNSPECIFIED));
        view.layout(0,0,width,view.getMeasuredHeight());
    }
    private static TextView text(View v,String prefix){
        if(v instanceof TextView&&((TextView)v).getText().toString().startsWith(prefix))return (TextView)v;
        if(v instanceof ViewGroup)for(int i=0;i<((ViewGroup)v).getChildCount();i++){TextView found=text(((ViewGroup)v).getChildAt(i),prefix);if(found!=null)return found;}
        return null;
    }
    @Test public void panelsSpanTheirRowAndPreserveEditingAcrossCollapseAndResize(){
        Context ctx=RuntimeEnvironment.getApplication();String[] selected={""};
        FantasyTiles tiles=new FantasyTiles(ctx,"",value->selected[0]=value);
        EditText field=new EditText(ctx);field.setText("unsaved form value");
        for(int i=0;i<5;i++)tiles.addSection("Section "+i,i==1?field:new TextView(ctx));
        layout(tiles,920);assertEquals(2,tiles.getChildCount());
        assertEquals(3,((ViewGroup)tiles.getChildAt(0)).getChildCount());
        text(tiles,"◇  Section 1").performClick();layout(tiles,920);
        assertEquals("Section 1",selected[0]);assertSame(field,tiles.getChildAt(1));assertTrue(field.getWidth()>880);
        text(tiles,"◇  Section 1").performClick();layout(tiles,920);assertNull(field.getParent());
        text(tiles,"◇  Section 1").performClick();layout(tiles,400);
        assertEquals(2,((ViewGroup)tiles.getChildAt(0)).getChildCount());assertSame(field,tiles.getChildAt(1));
        assertEquals("unsaved form value",field.getText().toString());
        text(tiles,"◇  Section 4").performClick();layout(tiles,400);assertNull(field.getParent());
        assertEquals("Section 4",selected[0]);
        assertEquals(1,FantasyTiles.columnsFor(360,1.5f));assertEquals(2,FantasyTiles.columnsFor(920,1.5f));
    }
    @Test public void settingsEditRealRuntimeWithoutWritingOnOpenOrRequiringLogin()throws Exception{
        Context context=RuntimeEnvironment.getApplication();
        android.content.SharedPreferences prefs=context.getSharedPreferences("runtime",0);
        prefs.edit().clear().putBoolean("fex",true).putBoolean("fex_x87",true)
            .putBoolean("dxvk_271",true).putInt("display_fps",60).commit();
        java.util.Map<String,?> before=prefs.getAll();
        MainActivity activity=Robolectric.buildActivity(MainActivity.class).get();
        try {
            LauncherSettings.State state=new LauncherSettings.State();
            state.open("display-performance","resolution");
            LauncherSettings settings=new LauncherSettings(activity,state);
            activity.setContentView(settings);layout(settings,920);
            Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
            assertEquals(before,prefs.getAll());
            Spinner resolution=settings.findViewWithTag("resolution");
            assertNotNull(resolution);
            resolution.setSelection(1);
            layout(settings,920);Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
            assertEquals("windowed540",prefs.getString("display_profile",""));
            assertTrue(ClientSettingsEditors.displaySummary(activity).contains(" 60 Hz "));
            Spinner rate=settings.findViewWithTag("frame-rate");assertEquals(FrameRateControl.CHOICES.size(),rate.getCount());assertEquals(0,rate.getSelectedItemPosition());
            rate.setSelection(FrameRateControl.CHOICES.indexOf("auto"));
            layout(settings,920);Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
            assertEquals("auto",FrameRateControl.chosen(prefs));assertTrue(ClientSettingsEditors.displaySummary(activity).contains(" Auto FPS "));
            for(String[] speedUp:new String[][]{{"quick-visibility",FrameRateControl.VISIBILITY},{"fast-core",FrameRateControl.FAST_CORE}}){
                Switch control=settings.findViewWithTag(speedUp[0]);assertTrue(control.isChecked());control.performClick();
                assertFalse(FrameRateControl.on(prefs,speedUp[1]));
            }
            ((Switch)settings.findViewWithTag("borderless")).performClick();
            ((Switch)settings.findViewWithTag("staged-geometry")).performClick();
            ((Switch)settings.findViewWithTag("turnip-sysmem")).performClick();
            ((Switch)settings.findViewWithTag("gameplay-acceleration")).performClick();
            assertFalse(prefs.getBoolean("borderless",true));
            assertTrue(prefs.getBoolean("dxvk_staged_buffers",false));
            assertTrue(prefs.getBoolean("turnip_sysmem",false));
            assertFalse(prefs.getBoolean("proot_acceleration",true));
            Spinner trial=settings.findViewWithTag("performance-trial");
            String[] trials={"none","one_compiler","cached_dynamic","gpl_fast"};
            assertEquals(trials.length,trial.getCount());
            for(int i=1;i<trials.length;i++){
                trial.setSelection(i);
                layout(settings,920);Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
                org.json.JSONObject request=new org.json.JSONObject();ClientRuntime.get(activity).applyGraphicsSettings(request);
                assertEquals(trials[i],request.getString("performance_trial"));
            }
            settings.findViewWithTag("tested-shaders").performClick();
            layout(settings,400);Shadows.shadowOf(android.os.Looper.getMainLooper()).idle();
            assertTrue(((Switch)settings.findViewWithTag("gameplay-acceleration")).isChecked());
            assertTrue(((Switch)settings.findViewWithTag("shader-workers")).isChecked());
            assertFalse(((Switch)settings.findViewWithTag("staged-geometry")).isChecked());
            assertFalse(((Switch)settings.findViewWithTag("turnip-sysmem")).isChecked());
            assertEquals(0,((Spinner)settings.findViewWithTag("performance-trial")).getSelectedItemPosition());
            assertEquals("windowed540",prefs.getString("display_profile",""));
            assertFalse(prefs.getBoolean("borderless",true));
            assertTrue(prefs.getBoolean("fex",false));assertEquals(60,prefs.getInt("display_fps",0));
            ((Switch)settings.findViewWithTag("fullscreen")).performClick();
            assertTrue(Fullscreen.enabled(activity));

            state.open("diagnostics-capture","startup-trace");
            settings=new LauncherSettings(activity,state);activity.setContentView(settings);layout(settings,400);
            ((Switch)settings.findViewWithTag("startup-trace")).performClick();
            assertTrue(prefs.getBoolean("startup_trace",false));
            assertFalse(prefs.getBoolean("dxvk_diagnostics",false));
            assertFalse(((Switch)settings.findViewWithTag("frame-profile")).isChecked());
            ((Switch)settings.findViewWithTag("frame-profile")).performClick();
            assertTrue(prefs.getBoolean("frame_profile",false));
        } finally {prefs.edit().clear().commit();ClientRuntime.resetAfterRestore();}
    }
    @Test public void provenFilteringDefaultsOnMigratesFAndPreservesExplicitOptOut()throws Exception{
        Context ctx=RuntimeEnvironment.getApplication();android.content.SharedPreferences prefs=ctx.getSharedPreferences("runtime",0);
        Field instance=ClientRuntime.class.getDeclaredField("instance");instance.setAccessible(true);instance.set(null,null);
        prefs.edit().clear().commit();ClientRuntime runtime=ClientRuntime.get(ctx);
        try{
            org.json.JSONObject request=new org.json.JSONObject();runtime.applyGraphicsSettings(request);
            assertTrue(request.getBoolean("proot_acceleration"));assertEquals("none",request.getString("performance_trial"));
            prefs.edit().putString("performance_trial","syscall_filter").putBoolean("dxvk_two_compilers",true).putBoolean("borderless",false).commit();
            runtime.applyGraphicsSettings(request);
            assertEquals("none",prefs.getString("performance_trial",""));assertEquals("none",request.getString("performance_trial"));
            assertTrue(request.getBoolean("proot_acceleration"));assertTrue(request.getBoolean("dxvk_two_compilers"));assertFalse(request.getBoolean("borderless"));
            prefs.edit().putBoolean("proot_acceleration",false).putString("performance_trial","syscall_filter").commit();
            ClientRuntime.migrateProvenAcceleration(ctx);runtime.applyGraphicsSettings(request);
            assertFalse(request.getBoolean("proot_acceleration"));assertEquals("none",request.getString("performance_trial"));
            prefs.edit().putString("performance_trial","cached_dynamic").commit();runtime.applyGraphicsSettings(request);
            assertEquals("cached_dynamic",request.getString("performance_trial"));assertFalse(request.getBoolean("proot_acceleration"));
        }finally{prefs.edit().clear().commit();instance.set(null,null);}
    }
}
