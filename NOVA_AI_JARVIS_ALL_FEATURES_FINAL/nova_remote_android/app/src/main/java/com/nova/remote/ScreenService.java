package com.nova.remote;
import android.app.*;
import android.content.*;
import android.graphics.*;
import android.hardware.display.*;
import android.media.*;
import android.media.projection.*;
import android.os.*;
import android.util.Base64;
import java.io.ByteArrayOutputStream;

public class ScreenService extends Service {
    static volatile ScreenService current;
    static volatile boolean controls=false;
    MediaProjection projection;VirtualDisplay display;ImageReader reader;HandlerThread thread;Handler worker;
    volatile String latest;volatile long frameAt;volatile String captureError="Waiting for first image";int captureWidth,captureHeight;
    BroadcastReceiver screenState;
    volatile boolean localMode=false;
    volatile String localStatus="";

    static boolean localActive(){ScreenService s=current;return s!=null&&s.localMode;}
    static boolean ready(){ScreenService s=current;return active()&&unlocked()&&matchingDisplay()&&s!=null&&s.latest!=null;}
    static String diagnostic(){ScreenService s=current;if(!active()||s==null)return "Capture not running";if(!unlocked())return "screen_off".equals(deviceState(s))?"Phone screen is off":"Unlock phone";if(!matchingDisplay())return "Display rotated; restart capture";return s.latest==null?s.captureError:"Frame available";}
    static android.util.DisplayMetrics metrics(Context c){android.util.DisplayMetrics dm=new android.util.DisplayMetrics();c.getSystemService(android.view.WindowManager.class).getDefaultDisplay().getRealMetrics(dm);return dm;}
    static String deviceState(Context c){
        if(!c.getSystemService(PowerManager.class).isInteractive())return "screen_off";
        if(c.getSystemService(KeyguardManager.class).isKeyguardLocked())return "locked";
        return "unlocked";
    }
    static boolean unlocked(){ScreenService s=current;return s!=null&&"unlocked".equals(deviceState(s));}
    static boolean matchingDisplay(){ScreenService s=current;if(s==null)return false;android.util.DisplayMetrics dm=metrics(s);return dm.widthPixels==s.captureWidth&&dm.heightPixels==s.captureHeight;}
    static boolean active(){ScreenService s=current;return s!=null&&(s.localMode?LocalLinkService.current!=null&&LocalLinkService.notificationsVisible(s)&&MainActivity.prefs(s).getBoolean("local_link_enabled",false):MainActivity.sharingEnabled(s))&&MainActivity.notificationsAllowed(s);}
    static String frame()throws Exception{
        ScreenService s=current;if(!ready()||s==null)throw new Exception(diagnostic());
        // MediaProjection may produce no new buffers for an unchanged screen.
        // Keep the last image only within this unlocked, active capture session.
        String image=s.latest;if(image==null)throw new Exception("Waiting for first image");return image;
    }
    @Override public int onStartCommand(Intent i,int flags,int id){
        if(i!=null&&"STOP".equals(i.getAction())){controls=false;stopSelf();return START_NOT_STICKY;}
        if(projection!=null)return START_NOT_STICKY;
        if(i==null||(i.getBooleanExtra("local",false)?LocalLinkService.current==null:!MainActivity.sharingEnabled(this))||!MainActivity.notificationsAllowed(this)){stopSelf();return START_NOT_STICKY;}
        localMode=i.getBooleanExtra("local",false);
        NotificationManager nm=getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("nova_screen","NOVA screen sharing",NotificationManager.IMPORTANCE_DEFAULT));
        PendingIntent stop=PendingIntent.getService(this,32,new Intent(this,ScreenService.class).setAction("STOP"),PendingIntent.FLAG_IMMUTABLE);
        startForeground(32,new Notification.Builder(this,"nova_screen").setSmallIcon(android.R.drawable.stat_notify_sync).setContentTitle("NOVA screen sharing").setContentText(localMode?"Local hotspot mirroring active. Tap Stop to end.":"Screen sharing active. Tap Stop to end the session.").addAction(android.R.drawable.ic_menu_close_clear_cancel,"Stop",stop).setCategory(Notification.CATEGORY_SERVICE).setOnlyAlertOnce(true).setOngoing(true).build());
        Intent data=i.getParcelableExtra("capture");
        if(data==null){stopSelf();return START_NOT_STICKY;}
        try{
            projection=getSystemService(MediaProjectionManager.class).getMediaProjection(i.getIntExtra("result",0),data);
            if(projection==null){stopSelf();return START_NOT_STICKY;}
            thread=new HandlerThread("nova-capture");thread.start();worker=new Handler(thread.getLooper());
            projection.registerCallback(new MediaProjection.Callback(){@Override public void onStop(){controls=false;stopSelf();}
                @Override public void onCapturedContentResize(int width,int height){if(width!=captureWidth||height!=captureHeight)controls=false;}
            },worker);
            android.util.DisplayMetrics dm=metrics(this);
            int width=dm.widthPixels,height=dm.heightPixels;captureWidth=width;captureHeight=height;
            float scale=Math.min(1f,(localMode?960f:640f)/Math.max(width,height));int w=Math.max(1,Math.round(width*scale)),h=Math.max(1,Math.round(height*scale));
            reader=ImageReader.newInstance(w,h,PixelFormat.RGBA_8888,2);
            reader.setOnImageAvailableListener(r->{try(Image image=r.acquireLatestImage()){
                if(image==null||!active()||SystemClock.elapsedRealtime()-frameAt<(localMode?125:700))return;
                Image.Plane p=image.getPlanes()[0];int padded=p.getRowStride()/p.getPixelStride();
                if(!unlocked()){latest=null;return;}
                // The final image row need not contain stride padding. Copy only actual pixels.
                java.nio.ByteBuffer src=p.getBuffer().duplicate();
                if(p.getPixelStride()!=4)throw new IllegalStateException("Unexpected image pixel format");
                java.nio.ByteBuffer packed=java.nio.ByteBuffer.allocate(w*h*4);
                for(int y=0;y<h;y++){
                    int offset=y*p.getRowStride();
                    if(offset+w*4>src.capacity())throw new IllegalStateException("Incomplete image row");
                    src.limit(src.capacity());src.position(offset);src.limit(offset+w*4);packed.put(src);
                }
                packed.flip();
                Bitmap crop=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
                try{
                    crop.copyPixelsFromBuffer(packed);
                    ByteArrayOutputStream out=new ByteArrayOutputStream();crop.compress(Bitmap.CompressFormat.JPEG,55,out);
                    String encoded=Base64.encodeToString(out.toByteArray(),Base64.NO_WRAP);
                    if(encoded.length()<=(localMode?500000:175000)&&active()&&unlocked()){latest=encoded;frameAt=SystemClock.elapsedRealtime();captureError="";}
                    else captureError="Image unavailable or too large";
                }finally{crop.recycle();}
            }catch(Exception e){captureError="Capture error: "+e.getClass().getSimpleName();android.util.Log.w("NOVA_SCREEN",captureError,e);}},worker);
            controls=i.getBooleanExtra("controls",false);current=this;
            screenState=new BroadcastReceiver(){@Override public void onReceive(Context c,Intent event){if(Intent.ACTION_SCREEN_OFF.equals(event.getAction())){latest=null;captureError="Phone screen is off";}}};
            IntentFilter filter=new IntentFilter(Intent.ACTION_SCREEN_OFF);
            if(Build.VERSION.SDK_INT>=33)registerReceiver(screenState,filter,Context.RECEIVER_NOT_EXPORTED);else registerReceiver(screenState,filter);
            display=projection.createVirtualDisplay("NOVA screen",w,h,dm.densityDpi,DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,reader.getSurface(),null,worker);

            // The OS projection token remains valid only for this approved session.
            // Stop explicitly, on link shutdown, or on MediaProjection.Callback.onStop().
        }catch(Exception e){stopSelf();}
        return START_NOT_STICKY;
    }
    @Override public void onDestroy(){
        controls=false;current=null;latest=null;
        if(screenState!=null){try{unregisterReceiver(screenState);}catch(Exception ignored){}}
        if(display!=null)display.release();if(reader!=null)reader.close();if(projection!=null)projection.stop();if(thread!=null)thread.quitSafely();
        stopForeground(STOP_FOREGROUND_REMOVE);super.onDestroy();
    }
    @Override public IBinder onBind(Intent i){return null;}
}
