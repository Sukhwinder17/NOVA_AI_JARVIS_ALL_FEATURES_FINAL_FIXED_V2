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
    volatile String latest;volatile long frameAt;int captureWidth,captureHeight;
    static android.util.DisplayMetrics metrics(Context c){android.util.DisplayMetrics dm=new android.util.DisplayMetrics();c.getSystemService(android.view.WindowManager.class).getDefaultDisplay().getRealMetrics(dm);return dm;}
    static boolean unlocked(){ScreenService s=current;return s!=null&&!s.getSystemService(KeyguardManager.class).isKeyguardLocked();}
    static boolean matchingDisplay(){ScreenService s=current;if(s==null)return false;android.util.DisplayMetrics dm=metrics(s);return dm.widthPixels==s.captureWidth&&dm.heightPixels==s.captureHeight;}
    static boolean active(){ScreenService s=current;return s!=null&&MainActivity.sharingEnabled(s)&&MainActivity.notificationsAllowed(s);}
    static String frame()throws Exception{
        ScreenService s=current;if(!active()||!unlocked()||!matchingDisplay()||s==null||s.latest==null||SystemClock.elapsedRealtime()-s.frameAt>5000)throw new Exception("Start an approved screen viewing session on the phone.");
        return s.latest;
    }
    @Override public int onStartCommand(Intent i,int flags,int id){
        if(i!=null&&"STOP".equals(i.getAction())){controls=false;stopSelf();return START_NOT_STICKY;}
        if(projection!=null)return START_NOT_STICKY;
        if(i==null||!MainActivity.sharingEnabled(this)||!MainActivity.notificationsAllowed(this)){stopSelf();return START_NOT_STICKY;}
        NotificationManager nm=getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("nova_screen","NOVA screen sharing",NotificationManager.IMPORTANCE_DEFAULT));
        PendingIntent stop=PendingIntent.getService(this,32,new Intent(this,ScreenService.class).setAction("STOP"),PendingIntent.FLAG_IMMUTABLE);
        startForeground(32,new Notification.Builder(this,"nova_screen").setSmallIcon(android.R.drawable.stat_notify_sync).setContentTitle("NOVA screen sharing").setContentText("Screen sharing active. Tap Stop to end the session.").addAction(android.R.drawable.ic_menu_close_clear_cancel,"Stop",stop).setOngoing(true).build());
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
            float scale=Math.min(1f,640f/Math.max(width,height));int w=Math.max(1,Math.round(width*scale)),h=Math.max(1,Math.round(height*scale));
            reader=ImageReader.newInstance(w,h,PixelFormat.RGBA_8888,2);
            reader.setOnImageAvailableListener(r->{try(Image image=r.acquireLatestImage()){
                if(image==null||!active()||SystemClock.elapsedRealtime()-frameAt<700)return;
                Image.Plane p=image.getPlanes()[0];int padded=p.getRowStride()/p.getPixelStride();
                Bitmap wide=Bitmap.createBitmap(padded,h,Bitmap.Config.ARGB_8888);wide.copyPixelsFromBuffer(p.getBuffer());
                Bitmap crop=Bitmap.createBitmap(wide,0,0,w,h);ByteArrayOutputStream out=new ByteArrayOutputStream();
                crop.compress(Bitmap.CompressFormat.JPEG,45,out);
                String encoded=Base64.encodeToString(out.toByteArray(),Base64.NO_WRAP);
                if(encoded.length()<=175000){latest=encoded;frameAt=SystemClock.elapsedRealtime();}
                if(crop!=wide)crop.recycle();wide.recycle();
            }catch(Exception ignored){}},worker);
            controls=i.getBooleanExtra("controls",false);current=this;
            display=projection.createVirtualDisplay("NOVA screen",w,h,dm.densityDpi,DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,reader.getSurface(),null,worker);
            // The OS projection token remains valid only for this approved session.
            // Stop explicitly, on link shutdown, or on MediaProjection.Callback.onStop().
        }catch(Exception e){stopSelf();}
        return START_NOT_STICKY;
    }
    @Override public void onDestroy(){
        controls=false;current=null;latest=null;
        if(display!=null)display.release();if(reader!=null)reader.close();if(projection!=null)projection.stop();if(thread!=null)thread.quitSafely();
        stopForeground(STOP_FOREGROUND_REMOVE);super.onDestroy();
    }
    @Override public IBinder onBind(Intent i){return null;}
}
