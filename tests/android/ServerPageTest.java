package io.github.russianranger.lsb;

import android.app.AlertDialog;
import android.content.*;
import android.graphics.*;
import android.os.Looper;
import android.view.*;
import android.widget.*;
import io.github.russianranger.lsb.core.FilesEx;
import java.io.*;
import java.lang.reflect.Field;
import java.util.Map;
import java.time.Duration;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.*;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33,manifest=Config.NONE,qualifiers="w920dp-h520dp-mdpi")
@LooperMode(LooperMode.Mode.PAUSED)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class ServerPageTest {
    private static TextView text(View v,String prefix){
        if(v instanceof TextView&&((TextView)v).getText().toString().startsWith(prefix))return (TextView)v;
        if(v instanceof ViewGroup)for(int i=0;i<((ViewGroup)v).getChildCount();i++){TextView found=text(((ViewGroup)v).getChildAt(i),prefix);if(found!=null)return found;}return null;
    }
    private static Button action(View view,String name){
        if(view instanceof Button&&name.contentEquals(((Button)view).getText()))return (Button)view;
        if(view instanceof ViewGroup)for(int i=0;i<((ViewGroup)view).getChildCount();i++){Button child=action(((ViewGroup)view).getChildAt(i),name);if(child!=null)return child;}
        return null;
    }
    private static EditText field(View v,String description){
        if(v instanceof EditText&&description.contentEquals(v.getContentDescription()))return (EditText)v;
        if(v instanceof ViewGroup)for(int i=0;i<((ViewGroup)v).getChildCount();i++){EditText found=field(((ViewGroup)v).getChildAt(i),description);if(found!=null)return found;}return null;
    }
    private static void capture(View v,int width,String name)throws Exception{
        v.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(0,View.MeasureSpec.UNSPECIFIED));v.layout(0,0,width,v.getMeasuredHeight());
        Bitmap b=Bitmap.createBitmap(width,v.getHeight(),Bitmap.Config.ARGB_8888);Canvas c=new Canvas(b);c.drawColor(0xff0c141f);v.draw(c);
        File target=new File("out/ui-previews",name);target.getParentFile().mkdirs();try(OutputStream out=new FileOutputStream(target)){assertTrue(b.compress(Bitmap.CompressFormat.PNG,100,out));}b.recycle();
    }
    private static View described(View view,String description){
        if(description.equals(view.getContentDescription()))return view;
        if(view instanceof ViewGroup)for(int i=0;i<((ViewGroup)view).getChildCount();i++){View found=described(((ViewGroup)view).getChildAt(i),description);if(found!=null)return found;}return null;
    }
    private static View content(MainActivity a)throws Exception{return (View)member(a,"content");}
    private static View selectStep(MainActivity a,int step)throws Exception {
        java.util.ArrayList<View> matches=new java.util.ArrayList<>();
        content(a).findViewsWithText(matches,"Step "+step+",",View.FIND_VIEWS_WITH_CONTENT_DESCRIPTION);
        assertEquals("one step selector",1,matches.size());assertTrue(matches.get(0).isEnabled());matches.get(0).performClick();
        assertEquals(step,member(a,"buildStep"));return content(a);
    }
    private static JSONObject source(String snapshot,String commit)throws Exception{return new JSONObject().put("snapshot_id",snapshot).put("repository","Russianranger/LSB-server").put("ref","test").put("commit",commit).put("origin","Russianranger/LSB-server @ "+commit).put("expected_client","30260904_1");}
    private static void writeSource(Context context,JSONObject identity)throws Exception{
        File directory=new File(MainActivity.storage(context),"server/current");FilesEx.text(new File(directory,"source-report.txt"),"Source: "+identity.optString("origin")+"\nExpected client: 30260904_1\n");
        FilesEx.text(new File(directory,"source-identity.json"),identity.toString());
    }
    @Test public void centralServerAccelerationDefaultsOnPreservesChoiceAndLocksDuringWork()throws Exception{
        Context ctx=RuntimeEnvironment.getApplication();Field singleton=ServerRuntime.class.getDeclaredField("instance");singleton.setAccessible(true);singleton.set(null,null);
        ServerRuntime sr=ServerRuntime.get(ctx);FilesEx.delete(sr.home);SharedPreferences server=ctx.getSharedPreferences("server",0),client=ctx.getSharedPreferences("runtime",0);
        server.edit().clear().commit();client.edit().putBoolean("proot_acceleration",true).commit();Map<String,?> before=client.getAll();
        FilesEx.text(new File(sr.logs,"proot-acceleration.json"),"{\"mode\":\"syscall_filter\"}");
        try{
            for(int state=0;state<4;state++){
                setMember(sr,"active",state==2);WorkService.busy=state==3;
                org.robolectric.android.controller.ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class,new Intent(ctx,MainActivity.class).putExtra("tab","Server")).setup();
                try{
                    MainActivity a=controller.get();text(content(a),"Server settings").performClick();
                    View settings=content(a);Switch acceleration=settings.findViewWithTag("proot_acceleration");assertNotNull(acceleration);
                    assertEquals(state==0,acceleration.isChecked());assertEquals(state<2,acceleration.isEnabled());assertNotNull(text(settings,"Last server start · Acceleration confirmed"));
                    if(state==0){assertFalse(server.contains("proot_acceleration"));acceleration.performClick();assertFalse(server.getBoolean("proot_acceleration",true));capture(settings,400,"server-runtime-settings-narrow.png");}
                    assertEquals(before,client.getAll());
                }finally{controller.pause().stop().destroy();Shadows.shadowOf(Looper.getMainLooper()).idle();}
            }
        }finally{WorkService.busy=false;setMember(sr,"active",false);FilesEx.delete(sr.home);server.edit().clear().commit();client.edit().clear().commit();singleton.set(null,null);}
    }
    @Test public void serverTabKeepsAccountsAndRecoveryAndLinksToBuild()throws Exception{
        Context ctx=RuntimeEnvironment.getApplication();Field singleton=ServerRuntime.class.getDeclaredField("instance");singleton.setAccessible(true);singleton.set(null,null);
        ServerRuntime sr=ServerRuntime.get(ctx);String id="11111111-1111-1111-1111-111111111111";
        FilesEx.text(new File(sr.root,"lsb-server-ready"),"ready");FilesEx.text(new File(sr.root,"lsb-server-tools-v4"),"ready");
        FilesEx.text(new File(sr.state,"active.json"),"{\"current\":\""+id+"\"}");
        FilesEx.text(new File(sr.state,"generations/"+id+"/deployment.json"),"{\"generation\":\""+id+"\",\"accounts\":1,\"characters\":1,\"expected_client\":\"30251204_1\"}");
        SharedPreferences prefs=ctx.getSharedPreferences("runtime",0);prefs.edit().putBoolean("proot_acceleration",true).putBoolean("dxvk_two_compilers",true).commit();Map<String,?> before=prefs.getAll();
        org.robolectric.android.controller.ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class,new Intent(ctx,MainActivity.class).putExtra("tab","Server")).setup();
        try{
            FantasyTiles tiles=(FantasyTiles)member(controller.get(),"tiles");View content=(View)member(controller.get(),"content");
            assertNull(text(content,"Server runtime acceleration"));assertNull(text(content,"Last server start:"));
            assertNull(text(tiles,"◇  Import your working server"));assertNull(text(tiles,"◇  Source builds & updates"));
            assertNotNull(text(tiles,"◇  Create account"));assertNotNull(text(tiles,"◇  Database backup & restore"));assertNotNull(text(content,"Open Build tab"));
            capture(tiles,920,"server-tiles-wide.png");text(tiles,"◇  Create account").performClick();
            assertTrue(text(tiles,"Create player account").isEnabled());
            EditText user=field(tiles,"New server account name"),password=field(tiles,"New server account password"),confirm=field(tiles,"Confirm server account password");
            assertNotNull(user);assertNotNull(password);assertNotNull(confirm);assertFalse(password.isSaveEnabled());assertFalse(confirm.isSaveEnabled());
            capture(tiles,920,"server-accounts-wide.png");capture(tiles,400,"server-accounts-narrow.png");
            user.setText("test account");password.setText("private-password");confirm.setText("different");text(tiles,"Create player account").performClick();
            AlertDialog dialog=org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog();assertNotNull(dialog);assertTrue(((TextView)dialog.findViewById(android.R.id.message)).getText().toString().contains("do not match"));dialog.dismiss();assertFalse(WorkService.busy);
            controller.pause();assertEquals("",password.getText().toString());assertEquals("",confirm.getText().toString());controller.resume();
            text(tiles,"◇  Database backup & restore").performClick();assertNull(text(tiles,"Restore imported database"));assertNotNull(text(tiles,"Restore previous server + database"));
            text(tiles,"◇  Database checkpoints").performClick();assertTrue(text(tiles,"Save database checkpoint").isEnabled());assertFalse(text(tiles,"Restore selected database checkpoint").isEnabled());
            assertNull(described(tiles,"Database checkpoint retention"));assertNotNull(text(tiles,"Keep the newest 5 checkpoints"));
            text(tiles,"Change checkpoint retention").performClick();Shadows.shadowOf(Looper.getMainLooper()).idle();
            Spinner retention=content(controller.get()).findViewWithTag("checkpoint_keep");assertEquals(4,retention.getCount());assertEquals(2,retention.getSelectedItemPosition());
            retention.setSelection(1);Shadows.shadowOf(Looper.getMainLooper()).idle();assertEquals(3,ctx.getSharedPreferences("server",0).getInt("checkpoint_keep",5));controller.get().onBackPressed();Shadows.shadowOf(Looper.getMainLooper()).idle();
            assertEquals("Server",member(controller.get(),"tab"));tiles=(FantasyTiles)member(controller.get(),"tiles");
            assertNotNull(text(tiles,"Keep the newest 3 checkpoints"));
            capture(tiles,920,"database-checkpoints-wide.png");capture(tiles,400,"database-checkpoints-narrow.png");
            text(tiles,"◇  Database backup & restore").performClick();text(tiles,"Prepare a replacement database on Build").performClick();assertEquals("Build",member(controller.get(),"tab"));assertEquals(3,member(controller.get(),"buildStep"));
            assertEquals(before,prefs.getAll());
        }finally{controller.pause().stop().destroy();FilesEx.delete(sr.home);prefs.edit().clear().commit();ctx.getSharedPreferences("server",0).edit().clear().commit();singleton.set(null,null);Shadows.shadowOf(Looper.getMainLooper()).idle();}
    }
    @Test public void buildTabRequiresCurrentToolsAndOffersWorkersWithoutDatabase()throws Exception{
        Context ctx=RuntimeEnvironment.getApplication();Field singleton=ServerRuntime.class.getDeclaredField("instance");singleton.setAccessible(true);singleton.set(null,null);
        ServerRuntime sr=ServerRuntime.get(ctx);FilesEx.delete(sr.home);ctx.getSharedPreferences("server",0).edit().clear().commit();
        FilesEx.text(new File(sr.root,"lsb-server-ready"),"ready");FilesEx.text(new File(sr.root,"lsb-server-tools-v3"),"old tools");
        writeSource(ctx,source("snapshot-a","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"));
        try{
            for(boolean toolsCurrent:new boolean[]{false,true})for(boolean busy:new boolean[]{false,true}){
                if(toolsCurrent)FilesEx.text(new File(sr.root,"lsb-server-tools-v4"),"ready");
                WorkService.busy=busy;
                org.robolectric.android.controller.ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class,new Intent(ctx,MainActivity.class).putExtra("tab","Build")).setup();
                try{
                    MainActivity a=controller.get();View content=content(a);
                    assertEquals(2,member(a,"buildStep"));assertNotNull(text(content,"Live build progress"));assertNotNull(text(content,"Workspace artifacts"));
                    assertEquals(toolsCurrent&&!busy,text(content,"Build fetched source with jemalloc").isEnabled());assertNull(described(content,"Build workers"));
                    if(!toolsCurrent&&!busy){assertTrue(text(content,"Update server runtime and build tools").isEnabled());capture(content,400,"build-tools-upgrade-narrow.png");}
                    text(content,"Change build defaults").performClick();
                    Spinner workers=content(a).findViewWithTag("jobs");assertEquals(16,workers.getCount());assertEquals(!busy,workers.isEnabled());
                    if(!busy){workers.setSelection(15);Shadows.shadowOf(Looper.getMainLooper()).idle();assertEquals(16,ctx.getSharedPreferences("server",0).getInt("jobs",0));}
                    a.onBackPressed();assertEquals("Build",member(a,"tab"));assertEquals(2,member(a,"buildStep"));assertNotNull(text(content(a),"Workers  j"+ctx.getSharedPreferences("server",0).getInt("jobs",2)));
                    assertNotNull(text(selectStep(a,1),"FETCHED SOURCE"));
                    assertFalse(text(selectStep(a,3),"Prepare database and stage this build").isEnabled());
                    assertFalse(action(selectStep(a,4),"Check staged build and database").isEnabled());
                    assertFalse(text(selectStep(a,5),"Deploy checked build and database").isEnabled());
                    assertFalse(sr.hasDatabaseImport());assertFalse(sr.deployment().has("generation"));
                }finally{controller.pause().stop().destroy();Shadows.shadowOf(Looper.getMainLooper()).idle();}
            }
        }finally{WorkService.busy=false;FilesEx.delete(sr.home);FilesEx.delete(new File(MainActivity.storage(ctx),"server"));ctx.getSharedPreferences("server",0).edit().clear().commit();singleton.set(null,null);}
    }
    @Test public void buildTabNamesDifferentFetchedBuiltAndStagedSourcesAndConfirmsReplacement()throws Exception{
        Context ctx=RuntimeEnvironment.getApplication();Field singleton=ServerRuntime.class.getDeclaredField("instance");singleton.setAccessible(true);singleton.set(null,null);
        ServerRuntime sr=ServerRuntime.get(ctx);FilesEx.delete(sr.home);ctx.getSharedPreferences("server",0).edit().clear().commit();
        FilesEx.text(new File(sr.root,"lsb-server-ready"),"ready");FilesEx.text(new File(sr.root,"lsb-server-tools-v4"),"ready");
        JSONObject selected=source("snapshot-new","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"),built=source("snapshot-built","bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"),stagedSource=source("snapshot-staged","cccccccccccccccccccccccccccccccccccccccc");
        writeSource(ctx,selected);
        String buildId="11111111-1111-4111-8111-111111111111",stagedBuildId="22222222-2222-4222-8222-222222222222",generation="33333333-3333-4333-8333-333333333333";
        JSONObject receipt=new JSONObject().put("state","passed").put("build_id",buildId).put("allocator","jemalloc").put("jobs",2).put("selected_source",built);
        receipt.put("programs",new org.json.JSONArray().put("xi_world").put("xi_map"));
        receipt.put("incremental",new JSONObject().put("mode","incremental").put("changed_files",1).put("removed_files",0)
            .put("rebuilt_programs",new org.json.JSONArray().put("xi_map")));
        FilesEx.text(new File(sr.state,"source-build/server/android-build.json"),receipt.toString());
        JSONObject stage=new JSONObject().put("state","staged").put("generation",generation).put("build_id",stagedBuildId).put("database_mode","fresh").put("selected_source",stagedSource).put("accounts",0).put("characters",0).put("expected_client","30260904_1");
        FilesEx.text(new File(sr.state,"staged.json"),stage.toString());
        org.robolectric.android.controller.ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class,new Intent(ctx,MainActivity.class).putExtra("tab","Build")).setup();
        try{
            MainActivity activity=controller.get();View content=(View)member(activity,"content");
            assertEquals(4,member(activity,"buildStep"));assertNotNull(text(content,"The staged pair uses an earlier build"));
            assertTrue(text(content,"STAGED PAIR").getText().toString().contains(stagedSource.getString("commit")));
            assertTrue(action(content,"Check staged build and database").isEnabled());
            content=selectStep(activity,1);assertTrue(text(content,"FETCHED SOURCE").getText().toString().contains(selected.getString("commit")));
            text(content,"Continue to Build").performClick();content=content(activity);
            assertTrue(text(content,"Incremental build").getText().toString().contains("1 added or changed · 0 removed"));
            assertTrue(text(content,"Incremental build").getText().toString().contains("Server executables reused · 1 of 2\nRebuilt · xi_map"));
            assertTrue(text(content,"COMPLETED BUILD").getText().toString().contains(built.getString("commit")));assertTrue(text(content,"COMPLETED BUILD").getText().toString().contains(buildId));
            assertNotNull(text(content,"This completed build is from a different"));assertFalse(text(selectStep(activity,5),"Deploy checked build and database").isEnabled());
            content=selectStep(activity,3);
            Spinner mode=(Spinner)described(content,"Staged database source");mode.setSelection(0);Shadows.shadowOf(Looper.getMainLooper()).idle();assertFalse(text(content,"Prepare database and stage this build").isEnabled());
            mode.setSelection(1);Shadows.shadowOf(Looper.getMainLooper()).idle();assertFalse(text(content,"Prepare database and stage this build").isEnabled());
            mode.setSelection(2);Shadows.shadowOf(Looper.getMainLooper()).idle();assertTrue(text(content,"Prepare database and stage this build").isEnabled());
            text(content,"Prepare database and stage this build").performClick();
            AlertDialog dialog=org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog();String message=((TextView)dialog.findViewById(android.R.id.message)).getText().toString();
            assertTrue(message.contains(buildId));assertTrue(message.contains(built.getString("commit")));assertTrue(message.contains("Existing progress is not copied."));dialog.getButton(AlertDialog.BUTTON_NEGATIVE).performClick();assertFalse(WorkService.busy);
            stage.put("state","checked");FilesEx.text(new File(sr.state,"staged.json"),stage.toString());
            java.lang.reflect.Method draw=MainActivity.class.getDeclaredMethod("draw");draw.setAccessible(true);draw.invoke(activity);content=(View)member(activity,"content");
            assertTrue(text(content,"Deploy checked build and database").isEnabled());text(content,"Deploy checked build and database").performClick();dialog=org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog();message=((TextView)dialog.findViewById(android.R.id.message)).getText().toString();
            assertTrue(message.contains(stagedBuildId));assertTrue(message.contains(generation));assertTrue(message.contains(stagedSource.getString("commit")));assertFalse(message.contains(selected.getString("commit")));assertTrue(message.contains("never rebuilds"));dialog.getButton(AlertDialog.BUTTON_NEGATIVE).performClick();assertFalse(WorkService.busy);
            capture(content,920,"build-workspace-wide.png");capture(content,400,"build-workspace-narrow.png");
            stage.put("stale_database",true).put("check_error","Current player data changed");FilesEx.text(new File(sr.state,"staged.json"),stage.toString());draw.invoke(activity);content=(View)member(activity,"content");
            assertEquals(4,member(activity,"buildStep"));assertNotNull(text(content,"Current player data changed after staging"));assertNotNull(text(content,"Check needs attention:"));
            assertFalse(action(content,"Check staged build and database").isEnabled());assertFalse(text(selectStep(activity,5),"Deploy checked build and database").isEnabled());

        }finally{controller.pause().stop().destroy();FilesEx.delete(sr.home);FilesEx.delete(new File(MainActivity.storage(ctx),"server"));ctx.getSharedPreferences("server",0).edit().clear().commit();singleton.set(null,null);Shadows.shadowOf(Looper.getMainLooper()).idle();}
    }
    @Test public void workspaceAdvancesOnNewReceiptsAndRecognizesAnAlreadyDeployedPair()throws Exception{
        Context ctx=RuntimeEnvironment.getApplication();
        Field singleton=ServerRuntime.class.getDeclaredField("instance");singleton.setAccessible(true);singleton.set(null,null);
        ServerRuntime sr=ServerRuntime.get(ctx);File checkout=new File(MainActivity.storage(ctx),"server");
        FilesEx.delete(sr.home);FilesEx.delete(checkout);
        FilesEx.text(new File(sr.root,"lsb-server-ready"),"ready");FilesEx.text(new File(sr.root,"lsb-server-tools-v4"),"ready");
        org.robolectric.android.controller.ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class,new Intent(ctx,MainActivity.class).putExtra("tab","Build")).setup();
        try{
            MainActivity activity=controller.get();
            java.lang.reflect.Method draw=MainActivity.class.getDeclaredMethod("draw");draw.setAccessible(true);
            assertEquals(1,member(activity,"buildStep"));
            JSONObject selected=source("snapshot","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa");writeSource(ctx,selected);
            draw.invoke(activity);assertEquals(2,member(activity,"buildStep"));
            String buildId="11111111-1111-4111-8111-111111111111",generation="22222222-2222-4222-8222-222222222222";
            JSONObject build=new JSONObject().put("build_id",buildId).put("state","passed").put("allocator","jemalloc").put("selected_source",selected);
            FilesEx.text(new File(sr.state,"source-build/server/android-build.json"),build.toString());
            draw.invoke(activity);assertEquals(3,member(activity,"buildStep"));
            Spinner mode=(Spinner)described(content(activity),"Staged database source");
            mode.setSelection(1);Shadows.shadowOf(Looper.getMainLooper()).idle();
            text(content(activity),"Change database defaults").performClick();
            controller.recreate();activity=controller.get();assertEquals("Settings",member(activity,"tab"));activity.onBackPressed();
            assertEquals(3,member(activity,"buildStep"));mode=(Spinner)described(content(activity),"Staged database source");
            assertEquals(1,mode.getSelectedItemPosition());
            JSONObject stage=new JSONObject().put("build_id",buildId).put("generation",generation).put("state","staged").put("database_mode","fresh").put("staged_from_generation",JSONObject.NULL);
            File stagedFile=new File(sr.state,"staged.json");FilesEx.text(stagedFile,stage.toString());
            draw.invoke(activity);assertEquals(4,member(activity,"buildStep"));
            stage.put("state","checked");FilesEx.text(stagedFile,stage.toString());
            draw.invoke(activity);assertEquals(5,member(activity,"buildStep"));assertTrue(action(content(activity),"Deploy checked build and database").isEnabled());
            FilesEx.text(new File(sr.state,"active.json"),new JSONObject().put("current",generation).toString());
            FilesEx.text(new File(sr.state,"generations/"+generation+"/deployment.json"),stage.toString());
            draw.invoke(activity);assertEquals(5,member(activity,"buildStep"));assertFalse(action(content(activity),"Deploy checked build and database").isEnabled());
            assertNotNull(text(content(activity),"This generation is active."));assertFalse(action(selectStep(activity,4),"Check staged build and database").isEnabled());
        }finally{controller.pause().stop().destroy();FilesEx.delete(sr.home);FilesEx.delete(checkout);singleton.set(null,null);Shadows.shadowOf(Looper.getMainLooper()).idle();}
    }

    private static Object member(Object instance,String name)throws Exception{
        Field field=instance.getClass().getDeclaredField(name);field.setAccessible(true);return field.get(instance);
    }
    private static void setMember(Object instance,String name,Object value)throws Exception{
        Field field=instance.getClass().getDeclaredField(name);field.setAccessible(true);field.set(instance,value);
    }
    private static void awaitText(TextView view,String expected)throws Exception{
        long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(5);
        while(!view.getText().toString().contains(expected)&&System.nanoTime()<deadline){
            Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(600));Thread.sleep(5);
        }
        assertTrue("Expected "+expected+" in "+view.getText(),view.getText().toString().contains(expected));
    }
    @Test public void compilerOutputRefreshesWhileBusyAndDiagnosticsSurvivesPauseAndCompletion()throws Exception{
        Context context=RuntimeEnvironment.getApplication();Field singleton=ServerRuntime.class.getDeclaredField("instance");singleton.setAccessible(true);singleton.set(null,null);
        ServerRuntime runtime=ServerRuntime.get(context);FilesEx.delete(runtime.home);
        FilesEx.text(new File(runtime.logs,"operation.log"),"[ 10%] Compiling first.cpp\n");setMember(runtime,"active",true);
        WorkService.busy=true;WorkService.message="Compiling the four server programs with jemalloc…";
        org.robolectric.android.controller.ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class,new Intent(context,MainActivity.class).putExtra("tab","Diagnostics")).setup();
        try{
            MainActivity activity=controller.get();TextView latest=(TextView)member(activity,"latestServerOutput"),body=(TextView)member(activity,"serverLogBody");
            awaitText(latest,"[ 10%]");awaitText(body,"first.cpp");assertEquals(View.VISIBLE,latest.getVisibility());
            FilesEx.text(new File(runtime.logs,"operation.log"),"[ 20%] Compiling second.cpp\n");awaitText(latest,"[ 20%]");awaitText(body,"second.cpp");
            controller.pause();String paused=body.getText().toString();FilesEx.text(new File(runtime.logs,"operation.log"),"[ 30%] Compiling third.cpp\n");
            Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(3));assertEquals(paused,body.getText().toString());
            controller.resume();awaitText(body,"third.cpp");
            // Completion retains the final tail and clears the active headline.
            FilesEx.text(new File(runtime.logs,"operation.log"),"[100%] Built target xi_map\n");setMember(runtime,"active",false);WorkService.busy=false;
            awaitText(body,"Built target xi_map");assertEquals(View.GONE,latest.getVisibility());
            capture((View)member(activity,"content"),400,"server-live-log-narrow.png");
            // A new server operation must not display the prior final line.
            setMember(runtime,"active",true);setMember(runtime,"logEpoch",runtime.logEpoch()+1);setMember(runtime,"logsReady",false);WorkService.busy=true;
            awaitText(body,"Waiting for server output");assertFalse(body.getText().toString().contains("xi_map"));assertEquals(View.GONE,latest.getVisibility());
        }finally{WorkService.busy=false;setMember(runtime,"active",false);controller.pause().stop().destroy();FilesEx.delete(runtime.home);singleton.set(null,null);Shadows.shadowOf(Looper.getMainLooper()).idle();}
    }
    @Test public void repeatedUnverifiedZipNamesDoNotImplyTheSameSource()throws Exception{
        java.lang.reflect.Method same=MainActivity.class.getDeclaredMethod("sameSource",JSONObject.class,JSONObject.class);same.setAccessible(true);
        JSONObject first=new JSONObject().put("origin","User-selected ZIP (revision unverified)"),second=new JSONObject(first.toString());
        assertEquals(false,same.invoke(null,first,second));
        first.put("snapshot_id","a");second.put("snapshot_id","b");assertEquals(false,same.invoke(null,first,second));
        second.put("snapshot_id","a");assertEquals(true,same.invoke(null,first,second));
    }
    @Test public void buildPageShowsLiveOutputWhileBuildControlsAreLocked()throws Exception{
        Context context=RuntimeEnvironment.getApplication();Field singleton=ServerRuntime.class.getDeclaredField("instance");singleton.setAccessible(true);singleton.set(null,null);
        ServerRuntime runtime=ServerRuntime.get(context);FilesEx.delete(runtime.home);
        FilesEx.text(new File(runtime.logs,"operation.log"),"[ 41%] Compiling build-page.cpp\n");setMember(runtime,"active",true);WorkService.busy=true;
        org.robolectric.android.controller.ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class,new Intent(context,MainActivity.class).putExtra("tab","Build")).setup();
        try{
            MainActivity activity=controller.get();TextView body=(TextView)member(activity,"serverLogBody");View content=(View)member(activity,"content");
            assertNotNull(text(content,"Live build progress"));assertFalse(text(content,"Fetch this source").isEnabled());assertFalse(text(selectStep(activity,2),"Build fetched source with jemalloc").isEnabled());body=(TextView)member(activity,"serverLogBody");
            awaitText(body,"[ 41%]");FilesEx.text(new File(runtime.logs,"operation.log"),"[ 42%] Linking xi_map\n");awaitText(body,"[ 42%]");
            controller.pause();String paused=body.getText().toString();FilesEx.text(new File(runtime.logs,"operation.log"),"[100%] Build complete\n");
            Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(2));assertEquals(paused,body.getText().toString());
            controller.resume();awaitText(body,"Build complete");
        }finally{WorkService.busy=false;setMember(runtime,"active",false);controller.pause().stop().destroy();FilesEx.delete(runtime.home);singleton.set(null,null);Shadows.shadowOf(Looper.getMainLooper()).idle();}
    }
    @Test public void serverLogButtonRemainsUsableDuringWorkAndDialogFollowsWithoutJumpingHistory()throws Exception{
        Context context=RuntimeEnvironment.getApplication();Field singleton=ServerRuntime.class.getDeclaredField("instance");singleton.setAccessible(true);singleton.set(null,null);
        ServerRuntime runtime=ServerRuntime.get(context);FilesEx.delete(runtime.home);
        StringBuilder lines=new StringBuilder();for(int i=0;i<150;i++)lines.append("compiler line ").append(i).append('\n');
        FilesEx.text(new File(runtime.logs,"operation.log"),lines.toString());setMember(runtime,"active",true);WorkService.busy=true;
        org.robolectric.android.controller.ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class,new Intent(context,MainActivity.class).putExtra("tab","Server")).setup();
        try{
            MainActivity activity=controller.get();FantasyTiles tiles=(FantasyTiles)member(activity,"tiles");text(tiles,"◇  Server logs").performClick();
            TextView button=text(tiles,"View server operation log");assertTrue(button.isEnabled());button.performClick();
            AlertDialog dialog=(AlertDialog)member(activity,"serverLogDialog");assertTrue(dialog.isShowing());
            TextView body=(TextView)member(activity,"serverLogDialogBody");ScrollView scroll=(ScrollView)member(activity,"serverLogDialogScroll");awaitText(body,"compiler line 149");
            // Finish initial layout/follow before the user starts reading history.
            Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(600));
            long now=android.os.SystemClock.uptimeMillis();MotionEvent down=MotionEvent.obtain(now,now,MotionEvent.ACTION_DOWN,20,20,0),cancel=MotionEvent.obtain(now,now+1,MotionEvent.ACTION_CANCEL,20,20,0);
            scroll.dispatchTouchEvent(down);scroll.dispatchTouchEvent(cancel);down.recycle();cancel.recycle();scroll.scrollTo(0,0);
            assertTrue(scroll.canScrollVertically(1));
            lines.append("[ 99%] Linking\n");FilesEx.text(new File(runtime.logs,"operation.log"),lines.toString());awaitText(body,"[ 99%]");assertEquals("Reading older output must preserve scroll position",0,scroll.getScrollY());
            scroll.scrollTo(0,body.getBottom());assertFalse(scroll.canScrollVertically(1));
            lines.append("[100%] Built target xi_map\n");FilesEx.text(new File(runtime.logs,"operation.log"),lines.toString());awaitText(body,"Built target xi_map");
            Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(600));assertFalse("An append follows when already at the bottom",scroll.canScrollVertically(1));
            // A touch after an append must also invalidate its queued follow.
            scroll.scrollTo(0,body.getBottom());assertFalse(scroll.canScrollVertically(1));
            java.lang.reflect.Method update=MainActivity.class.getDeclaredMethod("updateServerLogView",TextView.class,ScrollView.class,String.class);update.setAccessible(true);
            update.invoke(activity,body,scroll,body.getText()+"new output queued before touch\n");
            down=MotionEvent.obtain(now+2,now+2,MotionEvent.ACTION_DOWN,20,20,0);cancel=MotionEvent.obtain(now+2,now+3,MotionEvent.ACTION_CANCEL,20,20,0);
            body.dispatchTouchEvent(down);body.dispatchTouchEvent(cancel);down.recycle();cancel.recycle();scroll.scrollTo(0,0);
            Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(600));assertEquals("A stale follow must not override a later gesture",0,scroll.getScrollY());
            dialog.dismiss();Shadows.shadowOf(Looper.getMainLooper()).idle();assertNull(member(activity,"serverLogDialogBody"));
        }finally{WorkService.busy=false;setMember(runtime,"active",false);controller.pause().stop().destroy();FilesEx.delete(runtime.home);singleton.set(null,null);Shadows.shadowOf(Looper.getMainLooper()).idle();}
    }
}
